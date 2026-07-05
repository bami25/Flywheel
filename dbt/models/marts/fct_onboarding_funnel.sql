with users as (
    select user_id, account_id, role, signup_date
    from {{ ref('stg_users') }}
),

funnel_events as (
    select
        user_id,
        event_name as step_name,
        min(event_ts) as step_ts
    from {{ ref('stg_events') }}
    where event_name in (
        'signed_up', 'created_workspace', 'completed_setup',
        'connected_integration', 'created_first_project'
    )
    group by 1, 2
),

step_order as (
    select * from (values
        ('signed_up',             1),
        ('created_workspace',     2),
        ('completed_setup',       3),
        ('connected_integration', 4),
        ('created_first_project', 5)
    ) as t(step_name, step_order)
)

select
    fe.user_id,
    u.account_id,
    u.role,
    u.signup_date,
    so.step_name,
    so.step_order,
    fe.step_ts,
    date_diff('day', cast(u.signup_date as timestamp), fe.step_ts) as days_since_signup
from funnel_events fe
join users u on u.user_id = fe.user_id
join step_order so on so.step_name = fe.step_name
