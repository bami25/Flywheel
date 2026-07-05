with accounts as (
    select * from {{ ref('stg_accounts') }}
),

events as (
    select * from {{ ref('stg_events') }}
),

subs as (
    select * from {{ ref('stg_subscription_events') }}
),

bounds as (
    select date_trunc('month', greatest(
        (select max(event_ts) from events),
        (select cast(max(event_date) as timestamp) from subs)
    )) as max_month
),

all_months as (
    select unnest(generate_series(
        (select date_trunc('month', min(signup_date)) from accounts) + interval 1 month,
        (select max_month from bounds),
        interval 1 month
    )) as month
),

-- one row per account per "live" month: signup month + 1 through churn month
-- (or dataset end), mirroring the generator's monthly simulation loop
account_months as (
    select
        a.account_id,
        am.month
    from accounts a
    cross join all_months am
    cross join bounds b
    where am.month >= date_trunc('month', cast(a.signup_date as timestamp)) + interval 1 month
      and am.month <= least(
            date_trunc('month', cast(coalesce(a.churn_date, cast(b.max_month as date)) as timestamp)),
            b.max_month
          )
),

mau as (
    select
        account_id,
        date_trunc('month', event_ts) as month,
        count(distinct user_id)       as mau
    from events
    group by 1, 2
),

subs_state as (
    select
        am.account_id,
        am.month,
        s.seats_after,
        s.mrr_after,
        s.plan
    from account_months am
    left join subs s
        on s.account_id = am.account_id
       and s.event_date <= (am.month + interval 1 month - interval 1 day)
    qualify row_number() over (
        partition by am.account_id, am.month
        order by s.event_date desc, s.subscription_event_id desc
    ) = 1
),

joined as (
    select
        am.account_id,
        am.month,
        coalesce(mau.mau, 0) as mau,
        ss.seats_after       as seats,
        ss.mrr_after         as mrr,
        ss.plan
    from account_months am
    left join mau on mau.account_id = am.account_id and mau.month = am.month
    left join subs_state ss on ss.account_id = am.account_id and ss.month = am.month
),

utilisation as (
    select
        *,
        case
            when seats is null or seats = 0 then null
            else mau::double / seats
        end as utilisation
    from joined
),

flagged as (
    select
        *,
        (utilisation is not null and utilisation > 0.8) as is_high_utilisation
    from utilisation
),

-- streak length of consecutive months with the same is_high_utilisation value
-- (row_number gap trick); only the "true" streaks matter downstream
streaks as (
    select
        *,
        row_number() over (partition by account_id order by month) as rn,
        row_number() over (partition by account_id, is_high_utilisation order by month) as rn_within_flag
    from flagged
),

streak_len as (
    select
        *,
        row_number() over (
            partition by account_id, is_high_utilisation, (rn - rn_within_flag)
            order by month
        ) as streak_months
    from streaks
)

select
    account_id,
    month,
    mau,
    seats,
    mrr,
    plan,
    utilisation,
    is_high_utilisation,
    case when is_high_utilisation then streak_months else 0 end as high_util_streak_months,
    (is_high_utilisation and streak_months >= 2)                as is_expansion_qualified
from streak_len
order by account_id, month
