with accounts as (
    select * from {{ ref('stg_accounts') }}
),

user_rollup as (
    select
        account_id,
        count(*)                                as n_users,
        sum(case when activated then 1 else 0 end) as n_activated_users,
        bool_or(uses_automations)               as has_automations_adopter
    from {{ ref('dim_users') }}
    group by 1
),

expansions as (
    select distinct account_id
    from {{ ref('stg_subscription_events') }}
    where event_type = 'expansion'
),

latest_state as (
    select
        account_id,
        seats_after as current_seats,
        mrr_after   as current_mrr,
        plan        as current_plan
    from {{ ref('stg_subscription_events') }}
    qualify row_number() over (
        partition by account_id
        order by event_date desc, subscription_event_id desc
    ) = 1
)

select
    a.account_id,
    a.account_name,
    a.segment,
    a.acquisition_channel,
    a.signup_date,
    a.initial_plan,
    a.initial_seats,
    a.initial_mrr,
    a.churned,
    a.churn_date,
    coalesce(ur.n_users, 0)           as n_users,
    coalesce(ur.n_activated_users, 0) as n_activated_users,
    case
        when coalesce(ur.n_users, 0) = 0 then 0.0
        else ur.n_activated_users::double / ur.n_users
    end                                as activation_share,
    coalesce(ur.has_automations_adopter, false) as has_automations_adopter,
    (e.account_id is not null)        as expanded,
    ls.current_seats,
    ls.current_mrr,
    ls.current_plan
from accounts a
left join user_rollup ur on ur.account_id = a.account_id
left join expansions e on e.account_id = a.account_id
left join latest_state ls on ls.account_id = a.account_id
