import pytest
from databricks.sdk import WorkspaceClient


def test_creating_a_real_databricks_client_fails_with_the_reason() -> None:
    with pytest.raises(pytest.fail.Exception, match="must not create a real Databricks client"):
        WorkspaceClient()
