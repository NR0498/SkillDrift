from __future__ import annotations

import re

SKILLS = [
    "python",
    "javascript",
    "typescript",
    "react",
    "vue",
    "node.js",
    "rust",
    "golang",
    "java",
    "tensorflow",
    "pytorch",
    "llm",
    "rag",
    "transformers",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "spark",
    "kafka",
    "sql",
    "postgresql",
    "redis",
    "fastapi",
    "solr",
    "elasticsearch",
]

# Upstream job boards (notably RemoteOK) auto-tag unrelated non-tech roles with "golang"
# whenever the English verb "go" appears in text. Match these skills on title + description only.
SKILLS_IGNORING_UPSTREAM_TAGS = frozenset({"golang"})

SKILL_PATTERNS = {
    "node.js": r"(?i)(?<![\w])node(?:\.js|js)(?![\w])",
    "golang": (
        r"(?i)(?<![\w])(?:"
        r"golang|"
        r"go\s+(?:developer|engineer|programmer|backend|microservices?|services?|lang)|"
        r"(?:written|built|coded)\s+in\s+go|"
        r"go\s*/\s*golang|golang\s*/\s*go"
        r")(?![\w])"
    ),
    "react": r"(?i)(?<![\w])react(?:\.js|js)?(?![\w])",
    "vue": r"(?i)(?<![\w])vue(?:\.js|js)?(?![\w])",
    "java": r"(?i)(?<![\w])java(?![\w])",
    "javascript": r"(?i)(?<![\w])(?:javascript|java\s*script)(?![\w])|(?<![\w])JS(?![\w])",
    "typescript": r"(?i)(?<![\w])(?:typescript|type\s*script)(?![\w])",
    "sql": r"(?i)(?<![\w])sql(?![\w])",
    "llm": r"(?i)(?<![\w])(?:llms?|large language models?)(?![\w])",
    "rag": r"(?i)(?<![\w])(?:rag|retrieval[- ]augmented generation)(?![\w])",
}

TECH_TITLE_RE = re.compile(
    r"(?i)(?<![\w])(?:"
    r"software|engineer|developer|programmer|architect|devops|sre|platform|"
    r"backend|back[- ]end|frontend|front[- ]end|full[- ]?stack|data\s+scientist|"
    r"data\s+engineer|machine\s+learning|ml\s+engineer|ai\s+engineer|cloud|"
    r"infrastructure|security\s+engineer|cybersecurity|qa\s+engineer|sdet|"
    r"test\s+automation|mobile\s+developer|ios\s+developer|android\s+developer|"
    r"database\s+admin|dba|systems?\s+admin|sysadmin|embedded|firmware|blockchain|"
    r"web\s+developer|python|javascript|typescript|react|golang|rust|java|kubernetes"
    r")(?![\w])"
)

NON_TECH_TITLE_RE = re.compile(
    r"(?i)(?<![\w])(?:"
    r"administrative\s+assistant|executive\s+assistant|virtual\s+assistant|"
    r"social\s+media|payroll|procurement|data\s+entry|document\s+specialist|"
    r"client\s+success|customer\s+support|customer\s+service|recruiter|"
    r"human\s+resources|account\s+executive|sales\s+representative|copywriter|"
    r"bookkeeper|accountant|receptionist|content\s+writer|legal\s+counsel"
    r")(?![\w])"
)


def pattern_for(skill: str) -> str:
    return SKILL_PATTERNS.get(skill, rf"(?i)(?<![\w]){re.escape(skill)}(?![\w])")


def match_skill(skill: str, title: str, tags: str, description: str) -> bool:
    if skill in SKILLS_IGNORING_UPSTREAM_TAGS:
        searchable = f"{title or ''} {description or ''}"
    else:
        searchable = f"{title or ''} {tags or ''} {description or ''}"
    return bool(re.search(pattern_for(skill), searchable))


def is_tech_role(title: str, tags: str = "", description: str = "") -> bool:
    """Heuristic classifier separating software/data/infra roles from non-tech postings."""
    title_text = title or ""
    if TECH_TITLE_RE.search(title_text):
        return True
    if NON_TECH_TITLE_RE.search(title_text):
        return False
    # Check if at least two distinct tracked skills appear in title + description
    # (ignoring noisy upstream tags).
    body = f"{title_text} {description or ''}"
    skill_hits = sum(1 for skill in SKILLS if re.search(pattern_for(skill), body))
    return skill_hits >= 2
