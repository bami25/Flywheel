with source as (
    select * from {{ source('seeds', 'events') }}
)

select
    event_id,
    user_id,
    account_id,
    event_name,
    nullif(feature, '')            as feature,
    cast(event_ts as timestamp)    as event_ts
from source
