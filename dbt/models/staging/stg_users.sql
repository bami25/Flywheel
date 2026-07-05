with source as (
    select * from {{ source('seeds', 'users') }}
)

select
    user_id,
    account_id,
    role,
    cast(signup_date as date) as signup_date
from source
