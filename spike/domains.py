"""Provisional domain policies, not legal or employment advice."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Domain:
    owner_evidence: str
    applicant_evidence: str
    result: str

DOMAINS = {
    'freelance': Domain('accepted', 'accepted', 'service_accepted'),
    'work': Domain('hired', 'started', 'employment_started'),
    'learning': Domain('delivered', 'attended', 'learning_completed'),
}

def evidence_for(kind, *, owner):
    policy = DOMAINS.get(kind)
    if policy is None:
        return None
    return policy.owner_evidence if owner else policy.applicant_evidence
