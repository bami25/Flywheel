with source as (
    select * from {{ source('seeds', 'subscription_events') }}
)

select
    subscription_event_id,
    account_id,
    event_type,
    cast(event_date as date)   as event_date,
    cast(mrr_delta as double)  as mrr_delta,
    cast(mrr_after as double)  as mrr_after,
    cast(seats_after as integer) as seats_after,
    plan
from source
