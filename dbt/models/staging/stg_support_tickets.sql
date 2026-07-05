with source as (
    select * from {{ source('seeds', 'support_tickets') }}
)

select
    ticket_id,
    account_id,
    cast(created_at as date) as created_at,
    theme,
    severity,
    sentiment
from source
