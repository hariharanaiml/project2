"""Verified and curated learning resource repository for canonical technology skills.

Strict rules:
  - Real, official, verifiable documentation and tutorial URLs only.
  - Never fabricate fake URLs.
  - If a resource cannot be verified, url=None and is_verified=False as a suggested resource.
"""

from typing import TypedDict
from urllib.parse import urlparse


class ResourceDef(TypedDict):
    title: str
    resource_type: str
    url: str | None
    description: str
    is_verified: bool


TRUSTED_RESOURCE_DOMAINS: set[str] = {
    "docs.python.org",
    "realpython.com",
    "www.typescriptlang.org",
    "react.dev",
    "developer.mozilla.org",
    "fastapi.tiangolo.com",
    "www.postgresql.org",
    "git-scm.com",
    "docs.pytest.org",
    "docs.docker.com",
    "cheatsheetseries.owasp.org",
    "pandas.pydata.org",
    "matplotlib.org",
    "docs.scipy.org",
    "airflow.apache.org",
    "spark.apache.org",
    "docs.getdbt.com",
    "scikit-learn.org",
    "pytorch.org",
    "mlflow.org",
    "ubuntu.com",
    "aws.amazon.com",
    "kubernetes.io",
    "developer.hashicorp.com",
    "docs.github.com",
}


def validate_resource_url(url: str | None) -> tuple[str | None, bool, str]:
    """Validate a resource URL safely.

    Returns (sanitized_url, is_verified, verification_status).
    Rejects unsafe schemes (javascript:, data:, http://) and marks unknown domains unverified.
    """
    if not url or not isinstance(url, str):
        return None, False, "suggested"

    cleaned = url.strip()
    try:
        parsed = urlparse(cleaned)
    except Exception:
        return None, False, "unverified"

    if parsed.scheme != "https" or not parsed.netloc:
        return None, False, "unverified"

    host = parsed.netloc.lower().split(":")[0]
    if host in TRUSTED_RESOURCE_DOMAINS:
        return cleaned, True, "verified"

    # Non-allowlisted HTTPS URLs are never blindly marked verified
    return cleaned, False, "unverified"


VERIFIED_SKILL_RESOURCES: dict[str, list[ResourceDef]] = {
    "python": [
        {
            "title": "Official Python 3 Tutorial",
            "resource_type": "documentation",
            "url": "https://docs.python.org/3/tutorial/",
            "description": "Comprehensive official walkthrough of Python syntax, standard library, modules, and data structures.",
            "is_verified": True,
        },
        {
            "title": "Real Python: Python Best Practices",
            "resource_type": "tutorial",
            "url": "https://realpython.com/",
            "description": "Practical guides on idiomatic Python, virtual environments, and clean code patterns.",
            "is_verified": True,
        },
    ],
    "typescript": [
        {
            "title": "TypeScript Official Handbook",
            "resource_type": "documentation",
            "url": "https://www.typescriptlang.org/docs/handbook/intro.html",
            "description": "Definitive guide to TypeScript types, interfaces, generics, narrowing, and configuration.",
            "is_verified": True,
        },
    ],
    "react": [
        {
            "title": "React Official Documentation: Learn React",
            "resource_type": "documentation",
            "url": "https://react.dev/learn",
            "description": "Modern React guides covering components, hooks, state management, and reconciliation.",
            "is_verified": True,
        },
    ],
    "html-css": [
        {
            "title": "MDN Web Docs: Learn Web Development",
            "resource_type": "documentation",
            "url": "https://developer.mozilla.org/en-US/docs/Learn",
            "description": "Authoritative MDN tutorials on semantic HTML, accessible forms, CSS Flexbox, and CSS Grid.",
            "is_verified": True,
        },
    ],
    "rest-apis": [
        {
            "title": "FastAPI Official Tutorial",
            "resource_type": "documentation",
            "url": "https://fastapi.tiangolo.com/tutorial/",
            "description": "FastAPI guide covering path parameters, Pydantic request/response schemas, and dependency injection.",
            "is_verified": True,
        },
    ],
    "sql-databases": [
        {
            "title": "PostgreSQL Official Tutorial",
            "resource_type": "documentation",
            "url": "https://www.postgresql.org/docs/current/tutorial.html",
            "description": "Official guide on relational queries, joins, aggregates, constraints, and indexes.",
            "is_verified": True,
        },
    ],
    "git-version-control": [
        {
            "title": "Pro Git Book (Official)",
            "resource_type": "documentation",
            "url": "https://git-scm.com/doc",
            "description": "Complete reference on branching, merging, rebasing, and collaborative pull request workflows.",
            "is_verified": True,
        },
    ],
    "testing-qa": [
        {
            "title": "Pytest Official Getting Started Guide",
            "resource_type": "documentation",
            "url": "https://docs.pytest.org/en/stable/getting-started.html",
            "description": "Writing unit tests, assertions, fixtures, and dependency overrides.",
            "is_verified": True,
        },
    ],
    "docker-containers": [
        {
            "title": "Docker Official Quickstart",
            "resource_type": "documentation",
            "url": "https://docs.docker.com/get-started/",
            "description": "Writing Dockerfiles, managing container images, multi-stage builds, and Docker Compose.",
            "is_verified": True,
        },
    ],
    "auth-security": [
        {
            "title": "OWASP Authentication Cheat Sheet",
            "resource_type": "documentation",
            "url": "https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html",
            "description": "Industry standards for password hashing (Argon2), session management, and JWT security.",
            "is_verified": True,
        },
    ],
    "data-structures-algorithms": [
        {
            "title": "Python Data Structures Reference",
            "resource_type": "documentation",
            "url": "https://docs.python.org/3/tutorial/datastructures.html",
            "description": "Detailed explanation of lists, sets, dictionaries, complexity, and algorithmic operations.",
            "is_verified": True,
        },
    ],
    "pandas-numpy": [
        {
            "title": "Pandas Getting Started Tutorials",
            "resource_type": "documentation",
            "url": "https://pandas.pydata.org/docs/getting_started/index.html",
            "description": "DataFrames, series, indexing, grouping, aggregation, and tabular data transformations.",
            "is_verified": True,
        },
    ],
    "data-visualization": [
        {
            "title": "Matplotlib & Visual Storytelling Guide",
            "resource_type": "documentation",
            "url": "https://matplotlib.org/stable/users/explain/quick_start.html",
            "description": "Principles of chart design, line graphs, bar charts, distributions, and readability.",
            "is_verified": True,
        },
    ],
    "statistics-probability": [
        {
            "title": "SciPy Statistical Distributions & Tests",
            "resource_type": "documentation",
            "url": "https://docs.scipy.org/doc/scipy/reference/stats.html",
            "description": "Hypothesis testing, distributions, p-values, and statistical computing.",
            "is_verified": True,
        },
    ],
    "etl-pipelines": [
        {
            "title": "Apache Airflow Pipeline Fundamentals",
            "resource_type": "documentation",
            "url": "https://airflow.apache.org/docs/apache-airflow/stable/tutorial/index.html",
            "description": "Building idempotent DAGs, scheduling batch jobs, and monitoring data pipeline execution.",
            "is_verified": True,
        },
    ],
    "apache-spark": [
        {
            "title": "Apache Spark Quick Start",
            "resource_type": "documentation",
            "url": "https://spark.apache.org/docs/latest/quick-start.html",
            "description": "Distributed transformations, DataFrames, Spark SQL, and lazy evaluation in PySpark.",
            "is_verified": True,
        },
    ],
    "data-warehousing": [
        {
            "title": "dbt Dimensional Modeling Quickstart",
            "resource_type": "documentation",
            "url": "https://docs.getdbt.com/docs/build/projects",
            "description": "Star schemas, fact/dimension table architecture, and analytical data transformation.",
            "is_verified": True,
        },
    ],
    "machine-learning": [
        {
            "title": "Scikit-Learn Machine Learning in Python",
            "resource_type": "documentation",
            "url": "https://scikit-learn.org/stable/getting_started.html",
            "description": "Supervised learning, cross-validation, feature preprocessing, and pipeline design.",
            "is_verified": True,
        },
    ],
    "deep-learning": [
        {
            "title": "PyTorch Deep Learning Fundamentals",
            "resource_type": "documentation",
            "url": "https://pytorch.org/tutorials/beginner/basics/intro.html",
            "description": "Tensors, autograd, neural network modules, loss functions, and optimization loops.",
            "is_verified": True,
        },
    ],
    "mlops-evaluation": [
        {
            "title": "MLflow Experiment Tracking & Evaluation",
            "resource_type": "documentation",
            "url": "https://mlflow.org/docs/latest/getting-started/index.html",
            "description": "Logging metrics, artifact tracking, model serving, and validation thresholds.",
            "is_verified": True,
        },
    ],
    "linux-cli": [
        {
            "title": "Ubuntu Command Line for Beginners",
            "resource_type": "documentation",
            "url": "https://ubuntu.com/tutorials/command-line-for-beginners",
            "description": "Shell commands, file permissions, pipes, process management, and environment variables.",
            "is_verified": True,
        },
    ],
    "cloud-architecture": [
        {
            "title": "AWS Well-Architected Framework",
            "resource_type": "documentation",
            "url": "https://aws.amazon.com/architecture/well-architected/",
            "description": "Reliability, security, performance efficiency, and cost optimization architectural pillars.",
            "is_verified": True,
        },
    ],
    "kubernetes": [
        {
            "title": "Kubernetes Official Basics Tutorial",
            "resource_type": "documentation",
            "url": "https://kubernetes.io/docs/tutorials/kubernetes-basics/",
            "description": "Deployments, pods, services, scaling, rolling updates, and cluster architecture.",
            "is_verified": True,
        },
    ],
    "terraform-iac": [
        {
            "title": "Terraform Infrastructure as Code Tutorials",
            "resource_type": "documentation",
            "url": "https://developer.hashicorp.com/terraform/tutorials",
            "description": "Declarative syntax, state files, providers, modules, and execution plans.",
            "is_verified": True,
        },
    ],
    "cicd-devops": [
        {
            "title": "GitHub Actions CI/CD Quickstart",
            "resource_type": "documentation",
            "url": "https://docs.github.com/en/actions/quickstart",
            "description": "Building continuous integration workflows, automated testing, and deployment automation.",
            "is_verified": True,
        },
    ],
}


def get_resources_for_skill(skill_slug: str, task_title: str) -> list[ResourceDef]:
    """Retrieve verified resources for a skill, or provide structured suggested resources."""
    verified = VERIFIED_SKILL_RESOURCES.get(skill_slug, [])
    if verified:
        return verified

    # Fallback to clearly marked suggested resource (url=None, is_verified=False)
    return [
        {
            "title": f"Applied Practice Guide: {task_title}",
            "resource_type": "practice",
            "url": None,
            "description": f"Hands-on guided practice and code exercises focusing on {task_title}.",
            "is_verified": False,
        }
    ]
