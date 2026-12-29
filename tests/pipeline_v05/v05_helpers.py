"""Plain helpers shared by the 0.5 pipeline's tests (fixtures live in conftest.py)."""

from __future__ import annotations

from pipeline_v05.cv_schema import TailoredCVData


def sample_cv_data(**overrides) -> TailoredCVData:
    """Plain, valid CV content — no escaping edge cases."""
    data = dict(
        company_name="Globex",
        job_title="Staff Platform Engineer",
        summary="Engineer with 12 years of experience building distributed systems.",
        skills=["Kubernetes", "Terraform", "Go", "PostgreSQL", "AWS", "Observability"],
        experiences=[
            {
                "title": "Principal Platform Engineer",
                "company": "Northwind Logistics",
                "location": "Lisbon, Portugal",
                "dates": "March 2022 -- Present",
                "project_name": "Freight tracking",
                "role_summary": "Platform team owning freight event ingestion.",
                "duties": ["Owned the **event ingestion** architecture."],
            },
            {
                "title": "Senior SRE",
                "company": "Meridian Health",
                "location": "Barcelona, Spain",
                "dates": "August 2018 -- February 2022",
                "project_name": None,
                "role_summary": "Reliability lead for a clinical records platform.",
                "duties": ["Designed multi-region failover."],
            },
            {
                "title": "Backend Engineer",
                "company": "Cobalt Analytics",
                "location": "Berlin, Germany",
                "dates": "May 2014 -- July 2018",
                "project_name": None,
                "role_summary": "Backend work on a customer-facing analytics product.",
                "duties": ["Built a Go query engine."],
            },
        ],
    )
    data.update(overrides)
    return TailoredCVData(**data)
