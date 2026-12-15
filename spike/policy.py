"""Pure policy examples; not a complete authorization implementation."""
def can_read(member_active: bool, participant_ids: set[int], actor_id: int) -> bool:
    return member_active and actor_id in participant_ids

def can_verify(actor_active: bool, role: str, actor_unit: int, target_unit: int) -> bool:
    return actor_active and (role == 'central_admin' or (role == 'unit_representative' and actor_unit > 0 and actor_unit == target_unit))

def can_complete(*, kind: str, dispute: bool, confirmations: set[int], required: set[int]) -> bool:
    # Prototype covers only bilateral freelance. Other domains fail closed.
    return kind == 'freelance' and not dispute and bool(required) and required <= confirmations
