import re

# All 28 Indian States and 8 Union Territories (normalized lowercase lookup strings),
# including official historical / conjunction variants ("&" normalized to "and").
_RAW_STATES_AND_UTS: tuple[str, ...] = (
    # 28 States
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Orissa",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "Uttaranchal",
    "West Bengal",
    # 8 Union Territories
    "Andaman and Nicobar Islands",
    "Andaman & Nicobar Islands",
    "Andaman and Nicobar",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Dadra & Nagar Haveli and Daman & Diu",
    "Dadra and Nagar Haveli",
    "Daman and Diu",
    "Delhi",
    "NCT of Delhi",
    "New Delhi",
    "Jammu and Kashmir",
    "Jammu & Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
    "Pondicherry",
)


def normalise_vocab_token(value: str) -> str:
    """Normalize whitespace, hyphens, and ampersands for vocabulary comparison only."""
    cleaned = value.strip().lower().replace("&", " and ")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", cleaned)
    return " ".join(cleaned.split())


INDIAN_STATES_AND_UTS: frozenset[str] = frozenset(
    normalise_vocab_token(name) for name in _RAW_STATES_AND_UTS
)
