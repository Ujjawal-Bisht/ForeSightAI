
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    Identity,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from foresightai.database.base import Base


# --------------------------------------------------
# 1. ORIGINAL CUSTOMER REVIEWS
# --------------------------------------------------

class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        primary_key=True,
    )

    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)

    images: Mapped[list | None] = mapped_column(JSONB)

    asin: Mapped[str | None] = mapped_column(String(20))
    parent_asin: Mapped[str | None] = mapped_column(String(20))
    user_id: Mapped[str | None] = mapped_column(String(100))

    timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    helpful_vote: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    verified_purchase: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    text_normalized: Mapped[str | None] = mapped_column(Text)
    title_normalized: Mapped[str | None] = mapped_column(Text)

    review_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )

    raw_data: Mapped[dict] = mapped_column(JSONB, nullable=False)

    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    features: Mapped[list["ReviewFeature"]] = relationship(
        back_populates="review",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "rating BETWEEN 1 AND 5",
            name="ck_reviews_rating",
        ),
        CheckConstraint(
            "helpful_vote >= 0",
            name="ck_reviews_helpful_vote",
        ),
        Index("ix_reviews_asin", "asin"),
        Index("ix_reviews_parent_asin", "parent_asin"),
        Index("ix_reviews_user_id", "user_id"),
        Index("ix_reviews_timestamp", "timestamp"),
    )


# --------------------------------------------------
# 2. LLM-GENERATED REVIEW FEATURES
# --------------------------------------------------

class ReviewFeature(Base):
    __tablename__ = "review_features"

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        primary_key=True,
    )

    review_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )

    extraction_version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="v1",
    )

    extracted_features: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    canonical_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    review: Mapped["Review"] = relationship(
        back_populates="features",
    )

    embeddings: Mapped[list["ReviewEmbedding"]] = relationship(
        back_populates="feature",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint(
            "review_id",
            "extraction_version",
            name="uq_review_feature_version",
        ),
        Index("ix_review_features_review_id", "review_id"),
    )


# --------------------------------------------------
# 3. REVIEW EMBEDDINGS
# --------------------------------------------------

class ReviewEmbedding(Base):
    __tablename__ = "review_embeddings"

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        primary_key=True,
    )

    feature_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("review_features.id", ondelete="CASCADE"),
        nullable=False,
    )

    embedding: Mapped[list[float]] = mapped_column(
        Vector(384),
        nullable=False,
    )

    embedding_model: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    feature: Mapped["ReviewFeature"] = relationship(
        back_populates="embeddings",
    )

    __table_args__ = (
        UniqueConstraint(
            "feature_id",
            "embedding_model",
            name="uq_feature_embedding_model",
        ),
        Index("ix_review_embeddings_feature_id", "feature_id"),
    )
