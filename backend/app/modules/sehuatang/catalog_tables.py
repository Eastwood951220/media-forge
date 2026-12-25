"""Database tables for forum collection and subscription management."""

import sqlalchemy as sa


def tables(meta):
    def base(name, *cols):
        return sa.Table(
            "sehuatang_" + name,
            meta,
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "account_id",
                sa.Uuid,
                sa.ForeignKey("sehuatang_accounts.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("fid", sa.String(20), nullable=False),
            *cols
        )

    posts = base(
        "topics",
        sa.Column("tid", sa.String(30), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("author", sa.Text),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("discovered", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "tid"),
    )
    jobs = base(
        "collections",
        sa.Column("first_page", sa.Integer, nullable=False),
        sa.Column("interval_hours", sa.Integer, nullable=False),
        sa.Column("next_run", sa.DateTime(timezone=True)),
        sa.Column("page", sa.Integer, nullable=False),
        sa.Column("last_page", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("added", sa.Integer, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("events", sa.JSON, nullable=False),
    )
    subs = base(
        "subscriptions",
        sa.Column("keyword", sa.String(100), nullable=False),
        sa.Column("author", sa.String(100), nullable=False),
        sa.Column("next_scan", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "fid", "keyword", "author"),
    )
    return posts, jobs, subs
