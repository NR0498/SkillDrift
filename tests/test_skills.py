from skilldrift.skills import is_tech_role, match_skill
from skilldrift.text import repair_text, sanitize_http_url, strip_html


def test_golang_avoids_english_go_and_remoteok_noisy_tags():
    # Non-tech job auto-tagged "golang" by RemoteOK and containing English "go"
    assert not match_skill(
        "golang",
        title="Executive Assistant",
        tags="marketing, legal, golang, virtual assistant",
        description="Ready to go-to-market and help our leadership team go faster.",
    )
    # Real Go jobs match cleanly
    assert match_skill(
        "golang",
        title="Senior Backend Engineer",
        tags="backend, cloud",
        description="Build distributed microservices in Golang and PostgreSQL.",
    )
    assert match_skill(
        "golang",
        title="Go Developer",
        tags="backend",
        description="Maintain high-throughput APIs written in Go.",
    )


def test_java_javascript_typescript_boundaries():
    assert not match_skill("java", "Frontend Engineer", "javascript", "JavaScript and javadoc")
    assert match_skill("java", "Backend Engineer", "spring", "Experience with Java 17 and Kafka")
    assert not match_skill("typescript", "Analyst", "clearance", "Active TS/SCI clearance required")
    assert match_skill("typescript", "Frontend Engineer", "react", "Strong TypeScript skills")
    assert match_skill("javascript", "Web Dev", "", "Modern JavaScript / JS frameworks")
    assert not match_skill("node.js", "Network Ops", "", "Inspect each cluster node daily")
    assert match_skill("node.js", "Backend Dev", "", "Production Node.js APIs")


def test_is_tech_role_filters_non_tech_postings():
    assert is_tech_role("Senior Python Engineer", "python", "Build FastAPI services")
    assert is_tech_role("DevOps / SRE", "kubernetes", "Manage AWS clusters")
    assert not is_tech_role("Administrative Assistant", "golang, marketing", "Schedule meetings")
    assert not is_tech_role("Payroll Specialist", "golang, finance", "Process monthly payroll")
    assert not is_tech_role("Social Media Manager", "marketing", "Grow Instagram audience")
    assert not is_tech_role("Procurement Officer", "ops", "Manage vendor contracts")


def test_text_repair_and_url_sanitization():
    assert repair_text("Senior Engineer â€” Remote") == "Senior Engineer — Remote"
    assert strip_html("<p>Hello <b>World</b> &amp; team</p>") == "Hello World & team"
    assert sanitize_http_url("https://remoteok.com/remote-jobs/123") == (
        "https://remoteok.com/remote-jobs/123"
    )
    assert sanitize_http_url("http://example.com/job") == "http://example.com/job"
    assert sanitize_http_url("javascript:alert(1)") is None
    assert sanitize_http_url("data:text/html,<script>alert(1)</script>") is None
    assert sanitize_http_url("vbscript:msgbox(1)") is None
    assert sanitize_http_url("not-a-url") is None
