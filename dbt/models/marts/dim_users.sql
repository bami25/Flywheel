with users as (
    select * from {{ ref('stg_users') }}
),

invites as (
    select user_id, min(event_ts) as invited_ts
    from {{ ref('stg_events') }}
    where event_name = 'invited_teammate'
    group by 1
),

first_project as (
    select user_id, min(event_ts) as first_project_ts
    from {{ ref('stg_events') }}
    where event_name = 'created_first_project'
    group by 1
),

automations as (
    select distinct user_id
    from {{ ref('stg_events') }}
    where event_name = 'used_feature' and feature = 'automations'
)

select
    u.user_id,
    u.account_id,
    u.role,
    u.signup_date,
    i.invited_ts,
    (
        i.invited_ts is not null
        and date_diff('day', cast(u.signup_date as timestamp), i.invited_ts) <= 7
    )                                                                         as invited_within_7d,
    fp.first_project_ts,
    (
        fp.first_project_ts is not null
        and date_diff('day', cast(u.signup_date as timestamp), fp.first_project_ts) <= 14
    )                                                                         as activated,
    (a.user_id is not null)                                                   as uses_automations
from users u
left join invites i on i.user_id = u.user_id
left join first_project fp on fp.user_id = u.user_id
left join automations a on a.user_id = u.user_id
