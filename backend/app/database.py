from __future__ import annotations

from typing import Any

from pymongo import AsyncMongoClient


async def connect_database(
    uri: str,
    database_name: str,
    client_factory: Any = AsyncMongoClient,
) -> tuple[Any, Any]:
    client = client_factory(uri, serverSelectionTimeoutMS=5000)
    try:
        await client.admin.command("ping")
        database = client[database_name]
        await database.users.create_index("email", unique=True, name="users_email_unique")
        await database.workspaces.create_index(
            [("owner_id", 1), ("updated_at", -1)], name="workspaces_owner_updated"
        )
        await database.sessions.create_index("expires_at", expireAfterSeconds=0, name="sessions_expiry")
        await database.sessions.create_index("user_id", name="sessions_user")
        await database.papers.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("uploaded_at", -1)], name="papers_owner_workspace_uploaded"
        )
        await database.paper_segments.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("paper_id", 1), ("embedding_model", 1), ("segment_id", 1)],
            unique=True,
            name="paper_segments_owner_workspace_paper_model_segment_unique",
        )
        await database.paper_segments.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("embedding_model", 1)],
            name="paper_segments_workspace_model",
        )
        await database.syntheses.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="syntheses_owner_workspace_created",
        )
        await database.gap_discoveries.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="gap_discoveries_owner_workspace_created",
        )
        await database.contradiction_detections.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="contradiction_detections_owner_workspace_created",
        )
        await database.research_ideas.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="research_ideas_owner_workspace_created",
        )
        await database.code_syntheses.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="code_syntheses_owner_workspace_created",
        )
        await database.code_verifications.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="code_verifications_owner_workspace_created",
        )
        await database.final_research_reports.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("created_at", -1)],
            name="final_research_reports_owner_workspace_created",
        )
        await database.user_settings.create_index(
            "owner_id", unique=True, name="user_settings_owner_unique"
        )
        await database.code_verifications.create_index(
            [("owner_id", 1), ("workspace_id", 1), ("code_synthesis_id", 1)],
            unique=True,
            partialFilterExpression={"status": "running"},
            name="code_verifications_single_running_per_synthesis",
        )
        await database.code_syntheses.create_index(
            [("owner_id", 1), ("idea_generation_id", 1), ("idea_id", 1), ("source_revision", 1)],
            name="code_syntheses_idea_revision",
        )
        return client, database
    except Exception:
        await client.close()
        raise
