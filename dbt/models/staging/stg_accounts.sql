with source as (
    select * from {{ source('seeds', 'accounts') }}
)

select
    account_id,
    account_name,
    segment,
    acquisition_channel,
    cast(signup_date as date)          as signup_date,
    initial_plan,
    cast(initial_seats as integer)     as initial_seats,
    cast(initial_mrr as double)        as initial_mrr,
    cast(churned as boolean)           as churned,
    nullif(churn_date, '')::date       as churn_date
from source
