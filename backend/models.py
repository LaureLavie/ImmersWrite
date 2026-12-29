from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey, JSON,
    CheckConstraint, UniqueConstraint, Index, false,
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from database import Base
import enum



class UserRole(str, enum.Enum):
    auteur  = "auteur"
    lecteur = "lecteur"



class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('auteur','lecteur')", name="ck_users_role"),
    )

    id              = Column(Integer, primary_key=True, index=True)
    email           = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_confirmed = Column(Boolean, default=False, server_default=false(), nullable=False)
    role            = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    books = relationship("Book", back_populates="user")

class AlphaRegistration(Base):
    __tablename__ = "alpha_registrations"
    __table_args__ = (
        CheckConstraint("role IN ('auteur','lecteur')", name="ck_alpha_role"),
        CheckConstraint("statut IN ('en_attente','contacte','actif','refuse')", name="ck_alpha_statut"),
    )
 
    id              = Column(Integer, primary_key=True, index=True)
    role            = Column(String, nullable=False)
    email           = Column(String, nullable=True)
    answers         = Column(JSON, nullable=True)
    echo_ressenti   = Column(String, nullable=True)
    statut = Column(String, default="en_attente", server_default="en_attente", nullable=False)
    notes_admin     = Column(Text, nullable=True) 
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


Index("uq_alpha_email", func.lower(AlphaRegistration.email), unique=True)



class Book(Base):
    __tablename__ = "books"

    id           = Column(Integer, primary_key=True, index=True)

    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    title        = Column(String, nullable=False)
    author       = Column(String, nullable=False)   
    description  = Column(Text)
    cover_url    = Column(String)
    slug         = Column(String, unique=True, index=True, nullable=False)
    is_published = Column(Boolean, default=False, server_default=false(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


    user     = relationship("User", back_populates="books")
    chapters = relationship(
        "Chapter",
        back_populates="book",
        order_by="Chapter.order",
        cascade="all, delete-orphan",
    )



class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("book_id", "order", name="uq_chapters_book_order"),
    )

    id           = Column(Integer, primary_key=True, index=True)
    book_id = Column(Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=False)
    order        = Column(Integer, nullable=False)
    cover_url    = Column(String)
    title        = Column(String, nullable=False)
    content      = Column(Text)
    image_url    = Column(String)
    image_title  = Column(String)
    sound_url    = Column(String)
    sound_title  = Column(String)    
    is_published = Column(Boolean, default=False, server_default=false(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at   = Column(DateTime(timezone=True), onupdate=func.now())


    book   = relationship("Book", back_populates="chapters")

    medias = relationship(
        "Media",
        back_populates="chapter",
        cascade="all, delete-orphan",
    )
    views    = relationship("ChapterView",  back_populates="chapter", cascade="all, delete-orphan")
    echoes   = relationship("ChapterEcho",  back_populates="chapter", cascade="all, delete-orphan")
    comments = relationship(
        "Comment",
        back_populates="chapter",
        cascade="all, delete-orphan",
        primaryjoin="and_(Comment.chapter_id == Chapter.id, Comment.parent_id == None)",
    )


class Media(Base):
    __tablename__ = "media"
    __table_args__ = (
        CheckConstraint("type IN ('image','sound')", name="ck_media_type"),
    )

    id         = Column(Integer, primary_key=True, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)

    type       = Column(String, nullable=False)

    url        = Column(String, nullable=False)

    title      = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


    chapter = relationship("Chapter", back_populates="medias")



class GeneratedImage(Base):
    __tablename__ = "generated_images"

    id         = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="SET NULL"), nullable=True, index=True)
    prompt     = Column(String, nullable=False)
    url        = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class GeneratedAudio(Base):
    __tablename__ = "generated_audios"

    id         = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="SET NULL"), nullable=True, index=True)
    prompt     = Column(String, nullable=False)
    url        = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ChapterView(Base):
    __tablename__ = "chapter_views"

    id         = Column(Integer, primary_key=True, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    chapter = relationship("Chapter", back_populates="views")


class ChapterEcho(Base):
    __tablename__ = "chapter_echoes"
    __table_args__ = (
        CheckConstraint("type IN ('emerveillement','resonance','intrigue','tristesse','frisson')", name="ck_echo_type"),
    )

    id         = Column(Integer, primary_key=True, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    # emerveillement | resonance | intrigue | tristesse | frisson
    type       = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    chapter = relationship("Chapter", back_populates="echoes")


class Comment(Base):
    __tablename__ = "comments"

    id               = Column(Integer, primary_key=True, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    parent_id = Column(Integer, ForeignKey("comments.id", ondelete="CASCADE"), nullable=True, index=True)
    content          = Column(Text, nullable=False)
    is_author_reply = Column(Boolean, default=False, server_default=false(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    chapter  = relationship("Chapter", back_populates="comments")
    user     = relationship("User")
    replies  = relationship(
        "Comment",
        back_populates="parent",
        foreign_keys="Comment.parent_id",
        cascade="all, delete-orphan",
    )
    parent   = relationship("Comment", back_populates="replies", remote_side="Comment.id")

class QuestionnaireResponse(Base):
    __tablename__ = "questionnaire_responses"
 
    id           = Column(Integer, primary_key=True, index=True)
    profil       = Column(String, nullable=True)
    plateformes  = Column(Text, nullable=True)
    frustrations = Column(Text, nullable=True)
    rapport_ia   = Column(String, nullable=True)
    feature_cle  = Column(String, nullable=True)
    experience_ideale = Column(Text, nullable=True)
    budget       = Column(String, nullable=True)
    note         = Column(Integer, nullable=True)
    email        = Column(String, nullable=True)
    message      = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)