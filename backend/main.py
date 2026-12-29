from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig
import os
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import List
from dotenv import load_dotenv
from urllib.parse import quote, unquote
from utils import (
    hash_password,
    verify_password,
    generate_confirmation_token,
    verify_confirmation_token,
    generate_reset_token,
    verify_reset_token,
)
from pydantic import BaseModel as _BaseModel
import jwt
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"

import models
import schemas
from database import engine, get_db
from fastapi.responses import JSONResponse
from services import storage
from services.ai import AIError, get_audio_provider, get_image_provider

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Immers'Write API", version="1.0.0")

raw_origins = os.getenv("ALLOWED_ORIGINS", "")
origins = raw_origins.split(",") if raw_origins else []
origins.append("http://localhost:3000")

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(AIError)
async def ai_error_handler(_, exc: AIError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes")


conf = ConnectionConfig(
    MAIL_USERNAME=os.getenv("MAIL_USERNAME"),
    MAIL_PASSWORD=os.getenv("MAIL_PASSWORD"),
    MAIL_FROM=os.getenv("MAIL_FROM"),
    MAIL_PORT=int(os.getenv("MAIL_PORT", 587)),
    MAIL_SERVER=os.getenv("MAIL_SERVER"),
    MAIL_STARTTLS=_env_bool("MAIL_STARTTLS", True),
    MAIL_SSL_TLS=_env_bool("MAIL_SSL_TLS", False),
    USE_CREDENTIALS=True,
)

security = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> models.User:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if not email:
            raise HTTPException(status_code=401, detail="Token invalide")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expirée, reconnecte-toi")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Token invalide")

    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    return user


def require_auteur(current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.role != models.UserRole.auteur:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux auteurs",
        )
    return current_user


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES PUBLIQUES
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/")
def read_root():
    return {"message": "Bienvenue sur l'API Immers'Write ✦"}


@app.post("/register")
async def register(user: schemas.UserRegister, db: Session = Depends(get_db)):
    existing_user = db.query(models.User).filter(models.User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email déjà utilisé")

    new_user = models.User(
        email=user.email,
        hashed_password=hash_password(user.password),
        role=user.role,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    confirmation_token = generate_confirmation_token(new_user.email)
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
    confirm_link = f"{frontend_url.rstrip('/')}/confirm?token={confirmation_token}"

    message = MessageSchema(
        subject="Confirmez votre compte Immers'Write",
        recipients=[new_user.email],
        body=f"""
            <p>Bienvenue sur Immers'Write !</p>
            <p>Confirme ton compte en cliquant sur ce lien :</p>
            <p><a href="{confirm_link}">{confirm_link}</a></p>
            <p>Ce lien expire dans 24h.</p>
        """,
        subtype="html",
    )
    fm = FastMail(conf)
    await fm.send_message(message)

    return {"message": "Inscription réussie. Vérifie ton email pour confirmer ton compte."}


@app.get("/confirm/{token}") 
async def confirm_email(token: str, db: Session = Depends(get_db)):
    email = verify_confirmation_token(token)
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur non trouvé")
    if user.is_confirmed:
        return {"message": "Compte déjà confirmé"}
    user.is_confirmed = True
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"message": "Compte confirmé avec succès. Tu peux maintenant te connecter."}


@app.post("/login", response_model=schemas.Token)
async def login(credentials: schemas.UserLogin, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == credentials.email).first()


    if not user or not pwd_context.verify(credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect")

    if not user.is_confirmed:
        raise HTTPException(
            status_code=403,
            detail="Compte non confirmé. Vérifie ta boîte mail pour activer ton compte.",
        )

    access_token = jwt.encode(
        {
            "sub": user.email,
            "role": user.role,
            "exp": datetime.now(timezone.utc) + timedelta(hours=24),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": user.role,
    }


@app.post("/logout")
def logout(_: models.User = Depends(get_current_user)):  
    return {"message": "Déconnexion réussie. À bientôt dans l'univers."}


@app.post("/forgot-password")
async def forgot_password(
    request: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(models.User.email == request.email).first()
    if user:
        reset_token = generate_reset_token(user.email)
        reset_link = f"{os.getenv('FRONTEND_URL', 'http://localhost:3000').rstrip('/')}/reset-password?token={reset_token}"
        message = MessageSchema(
            subject="Réinitialisation de ton mot de passe Immers'Write",
            recipients=[user.email],
            body=f"""
                <p>Tu as demandé à réinitialiser ton mot de passe.</p>
                <p><a href="{reset_link}">Clique ici pour créer un nouveau mot de passe</a></p>
                <p>Ce lien expire dans <strong>1 heure</strong>.</p>
                <p>Si tu n'es pas à l'origine de cette demande, ignore cet email.</p>
            """,
            subtype="html",
        )
        fm = FastMail(conf)
        await fm.send_message(message)
    return {"message": "Si cet email existe, un lien de réinitialisation a été envoyé."}


@app.post("/reset-password")
async def reset_password(
    request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)
):
    email = verify_reset_token(request.token)
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    user.hashed_password = hash_password(request.new_password)
    db.commit()
    return {"message": "Mot de passe réinitialisé avec succès."}

# ─── ROUTE ALPHA REGISTRATION ───────────────────────────────────────────────
 
@app.post("/alpha-registration", response_model=schemas.AlphaRegistrationResponse, status_code=201)
async def register_alpha_tester(
    data: schemas.AlphaRegistrationCreate,
    db: Session = Depends(get_db),
):
    # Vérifie si cet email est déjà inscrit (seulement si un email est fourni)
    if data.email:
        already = db.query(models.AlphaRegistration).filter(
            models.AlphaRegistration.email == data.email
        ).first()
        if already:
            raise HTTPException(
                status_code=400,
                detail="Cette adresse email est déjà inscrite sur la liste alpha."
            )
 
    new_registration = models.AlphaRegistration(
        role          = data.role,
        email         = data.email,
        answers       = data.answers,
        echo_ressenti = data.echo_ressenti,
        statut        = "en_attente",
    )
    db.add(new_registration)
    db.commit()
    db.refresh(new_registration)
 
    # Email de confirmation si l'utilisateur a laissé son adresse
    if new_registration.email:
        message = MessageSchema(
            subject="Immers'Write — Ton inscription a bien été reçue ✦",
            recipients=[new_registration.email],
            body=f"""<div style="font-family: Georgia, serif; max-width: 560px; margin: 0 auto; color: #1a1a2e;">
      <h1 style="color: #B38839; font-size: 1.6rem; margin-bottom: 1rem;">
        {("L'atelier t'attend, Artiste." if data.role == 'auteur' else "Bienvenue de l'autre côté du seuil, Passeur.")}
      </h1>
      <p style="line-height: 1.8; font-size: 1rem;">
        Ton inscription pour la version test d'Immers'Write a bien été reçue.
      </p>
      <p style="line-height: 1.8; font-size: 1rem;">
        Tu seras parmi les premiers à franchir le seuil quand tu seras prêt à ouvrir
        ton immagination en <strong>juin 2026</strong>.
      </p>
      <p style="line-height: 1.8; font-size: 1rem;">
        D'ici là, suis l'aventure sur le blog :
        <a href="https://immerswrite.blogspot.com" style="color: #B38839;">
          immerswrite.blogspot.com
        </a>
      </p>
      <p style="margin-top: 2rem; font-style: italic; color: #B38839; font-size: 0.9rem;">
        "Where words become worlds"
      </p>
      <p style="font-size: 0.8rem; color: #888; margin-top: 2rem;">
        Tu reçois cet email car tu t'es inscrit sur immerswrite.com.
        Pour te désinscrire, réponds à cet email avec "désabonnement".
      </p>
    </div>""",
            subtype="html",
        )
        fm = FastMail(conf)
        await fm.send_message(message)
 
    return new_registration
 
 
# ─── ROUTES ADMIN — consultation des candidatures (protégées) ────────────────
 
@app.get("/admin/alpha-registrations", response_model=list[schemas.AlphaRegistrationAdmin])
def get_alpha_registrations(
    statut: str = None,
    role: str = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "immerswrite@gmail.com")
    if current_user.email != ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Accès réservé à l'administratrice.")
 
    query = db.query(models.AlphaRegistration)
    if statut:
        query = query.filter(models.AlphaRegistration.statut == statut)
    if role:
        query = query.filter(models.AlphaRegistration.role == role)
 
    return query.order_by(models.AlphaRegistration.created_at.desc()).all()
 
 
@app.patch("/admin/alpha-registrations/{registration_id}", response_model=schemas.AlphaRegistrationAdmin)
def update_alpha_registration(
    registration_id: int,
    statut: str = None,
    notes_admin: str = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "immerswrite@gmail.com")
    if current_user.email != ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Accès réservé à l'administratrice.")
 
    registration = db.query(models.AlphaRegistration).filter(
        models.AlphaRegistration.id == registration_id
    ).first()
    if not registration:
        raise HTTPException(status_code=404, detail="Candidature introuvable.")
 
    STATUTS_VALIDES = {"en_attente", "contacte", "actif", "refuse"}
    if statut:
        if statut not in STATUTS_VALIDES:
            raise HTTPException(
                status_code=400,
                detail=f"Statut invalide. Valeurs acceptées : {STATUTS_VALIDES}"
            )
        registration.statut = statut
 
    if notes_admin is not None:
        registration.notes_admin = notes_admin
 
    db.commit()
    db.refresh(registration)
    return registration

# ─────────────────────────────────────────────────────────────────────────────
# ROUTES IMAGES (Génératiuon d'images par chapitre, protégées auteur uniquement)
# ─────────────────────────────────────────────────────────────────────────────

def get_user_image_count(user_id: int, db: Session) -> int:
    return db.query(models.GeneratedImage).filter(
        models.GeneratedImage.user_id == user_id
    ).count()


def save_image_to_db(user_id: int, chapter_id: int, url: str, prompt: str, db: Session) -> models.GeneratedImage:
    image = models.GeneratedImage(
        user_id=user_id,
        chapter_id=chapter_id,
        url=url,
        prompt=prompt
    )
    db.add(image)
    db.commit()
    db.refresh(image)
    return image


def _require_own_chapter(user_id: int, chapter_id: int, db: Session) -> models.Chapter:
    chapter = (
        db.query(models.Chapter)
        .join(models.Book)
        .filter(models.Chapter.id == chapter_id, models.Book.user_id == user_id)
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre introuvable.")
    return chapter


@app.post("/images/generate", response_model=schemas.ImageResponse)
async def generate_chapter_image(
    request: schemas.ImageRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur), 
):
    # 1. Vérifier le quota
    count = get_user_image_count(current_user.id, db)
    if count >= 10:
        raise HTTPException(
            status_code=429,
            detail=f"Quota atteint : {count}/10 images utilisées pour la phase alpha."
        )

    # 2. Vérifier que le chapitre appartient bien à l'autrice
    _require_own_chapter(current_user.id, request.chapter_id, db)

    # Générer (quel que soit le fournisseur) puis stocker durablement
    png = await get_image_provider().generate(request.prompt)
    image_url = await storage.upload(png, "image")

    # 3. Sauvegarder en BDD
    saved_image = save_image_to_db(
        user_id=current_user.id,
        chapter_id=request.chapter_id,
        url=image_url,
        prompt=request.prompt,
        db=db
    )

    return saved_image


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES LIVRES (lecture publique / écriture auteur uniquement)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/books", response_model=List[schemas.BookResponse])
def get_books(db: Session = Depends(get_db)):
    """Public — liste les livres publiés"""
    return db.query(models.Book).filter(models.Book.is_published == True).all()


@app.get("/books/{slug}", response_model=schemas.BookResponse)
def get_book(slug: str, db: Session = Depends(get_db)):
    """Public — détail d'un livre"""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    return book


@app.post("/books", response_model=schemas.BookResponse)
def create_book(
    book: schemas.BookCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),   # ← protégé auteur
):
    existing = db.query(models.Book).filter(models.Book.slug == book.slug).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ce slug existe déjà")
    db_book = models.Book(**book.model_dump())
    db.add(db_book)
    db.commit()
    db.refresh(db_book)
    return db_book


@app.put("/books/{slug}", response_model=schemas.BookResponse)
def update_book(
    slug: str,
    book: schemas.BookCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),   # ← protégé auteur
):
    db_book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not db_book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    for key, value in book.model_dump().items():
        setattr(db_book, key, value)
    db.commit()
    db.refresh(db_book)
    return db_book


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES CHAPITRES
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/books/{slug}/chapters", response_model=List[schemas.ChapterResponse])
def get_chapters(slug: str, db: Session = Depends(get_db)):
    """Public — liste les chapitres publiés d'un livre"""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    return (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.is_published == True)
        .order_by(models.Chapter.order)
        .all()
    )


@app.get("/books/{slug}/chapters/{order}", response_model=schemas.ChapterResponse)
def get_chapter(slug: str, order: int, db: Session = Depends(get_db)):
    """Public — détail d'un chapitre publié"""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == book.id,
            models.Chapter.order == order,
            models.Chapter.is_published == True,
        )
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")
    return chapter


@app.post("/books/{slug}/chapters", response_model=schemas.ChapterResponse)
def create_chapter(
    slug: str,
    chapter: schemas.ChapterCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),   # ← protégé auteur
):
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    existing = (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.order == chapter.order)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail=f"Un chapitre avec l'ordre {chapter.order} existe déjà")
    db_chapter = models.Chapter(**chapter.model_dump(), book_id=book.id)
    db.add(db_chapter)
    db.commit()
    db.refresh(db_chapter)
    return db_chapter


@app.put("/books/{slug}/chapters/{order}", response_model=schemas.ChapterResponse)
def update_chapter(
    slug: str,
    order: int,
    chapter: schemas.ChapterUpdate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),
):
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    db_chapter = (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.order == order)
        .first()
    )
    if not db_chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")
    for key, value in chapter.model_dump(exclude_unset=True).items():
        setattr(db_chapter, key, value)
    db.commit()
    db.refresh(db_chapter)
    return db_chapter


@app.delete("/books/{slug}/chapters/{order}", status_code=204)
def delete_chapter(
    slug: str,
    order: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),
):
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    db_chapter = (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.order == order)
        .first()
    )
    if not db_chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")
    db.delete(db_chapter)
    db.commit()


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES AUTEUR  — PROJET 
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/author/project", response_model=schemas.BookResponse)
def get_my_project(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
  
    project = (
        db.query(models.Book)
        .filter(models.Book.user_id == current_user.id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Aucun projet trouvé. Crée ton premier projet !")
    return project


@app.post("/author/project", response_model=schemas.BookResponse, status_code=201)
def create_my_project(
    data: schemas.ProjectCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
   
    existing = (
        db.query(models.Book)
        .filter(models.Book.user_id == current_user.id)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Tu as déjà un projet. Pour cette version test, 1 seul projet est autorisé.",
        )

    slug_exists = db.query(models.Book).filter(models.Book.slug == data.slug).first()
    if slug_exists:
        raise HTTPException(status_code=400, detail=f"Le slug '{data.slug}' est déjà utilisé. Choisis-en un autre.")


    new_book = models.Book(
        user_id     = current_user.id,
        title       = data.title,
        author      = data.author_name,
        description = data.description,
        cover_url   = data.cover_url,
        slug        = data.slug,
        is_published= False, 
    )
    db.add(new_book)
    db.commit()
    db.refresh(new_book)
    return new_book


@app.put("/author/project", response_model=schemas.BookResponse)
def update_my_project(
    data: schemas.ProjectUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
 
    project = db.query(models.Book).filter(models.Book.user_id == current_user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Projet introuvable.")

    # exclude_unset=True → ne modifie QUE les champs envoyés
    for key, value in data.model_dump(exclude_unset=True).items():
        # "author_name" dans le schéma → "author" dans le modèle
        if key == "author_name":
            setattr(project, "author", value)
        else:
            setattr(project, key, value)

    db.commit()
    db.refresh(project)
    return project

@app.delete("/author/project", response_model=schemas.DeleteProjectResponse)
def delete_my_project(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):

    # ── Récupère le projet ────────────────────────────────────────────────────
    project = db.query(models.Book).filter(models.Book.user_id == current_user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Aucun projet à supprimer.")
 
    # ── Mémorise les infos AVANT suppression (elles seront perdues après) ─────
    project_id    = project.id
    project_title = project.title
    # len() sur la relation lazy-loaded → compte les chapitres liés
    chapters_count = len(project.chapters)
 
    # ── Suppression en cascade ──────────────────────────────────────────────── 
    db.delete(project)
    db.commit()
 
    # ── Réponse de confirmation ───────────────────────────────────────────────
    return schemas.DeleteProjectResponse(
        message=f"Le projet \"{project_title}\" a été supprimé définitivement.",
        deleted_project_id=project_id,
        deleted_project_title=project_title,
        chapters_deleted=chapters_count,
    )


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES AUTEUR  — CHAPITRES
# ─────────────────────────────────────────────────────────────────────────────

def _get_author_project_or_404(user_id: int, db: Session) -> models.Book:

    project = db.query(models.Book).filter(models.Book.user_id == user_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Tu n'as pas encore de projet.")
    return project


def _get_chapter_or_404(book_id: int, order: int, db: Session) -> models.Chapter:

    chapter = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == book_id,
            models.Chapter.order == order,
        )
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail=f"Chapitre {order} introuvable.")
    return chapter


@app.get("/author/project/chapters", response_model=list[schemas.ChapterResponse])
def get_my_chapters(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
  
    project = _get_author_project_or_404(current_user.id, db)
    return (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == project.id)
        .order_by(models.Chapter.order)
        .all()
    )


@app.post("/author/project/chapters", response_model=schemas.ChapterResponse, status_code=201)
def create_my_chapter(
    chapter: schemas.ChapterCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
  
    project = _get_author_project_or_404(current_user.id, db)

    # Vérification ordre unique
    existing = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == project.id,
            models.Chapter.order == chapter.order,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Un chapitre avec l'ordre {chapter.order} existe déjà.",
        )

    db_chapter = models.Chapter(**chapter.model_dump(), book_id=project.id)
    db.add(db_chapter)
    db.commit()
    db.refresh(db_chapter)
    return db_chapter


@app.get("/author/project/chapters/{order}", response_model=schemas.ChapterResponse)
def get_my_chapter(
    order: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):

    project = _get_author_project_or_404(current_user.id, db)
    return _get_chapter_or_404(project.id, order, db)


@app.put("/author/project/chapters/{order}", response_model=schemas.ChapterResponse)
def update_my_chapter(
    order: int,
    data: schemas.ChapterUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):

    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)

   

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(chapter, key, value)

    db.commit()
    db.refresh(chapter)
    return chapter


@app.delete("/author/project/chapters/{order}", status_code=204)
def delete_my_chapter(
    order: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)


    db.delete(chapter)
    db.commit()


@app.post("/author/project/chapters/{order}/publish", response_model=schemas.ChapterResponse)
def publish_my_chapter(
    order: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
 
    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)

    if chapter.is_published:
        raise HTTPException(status_code=400, detail="Ce chapitre est déjà publié.")

    if not chapter.title or not chapter.content:
        raise HTTPException(
            status_code=400,
            detail="Un titre et un contenu sont requis avant de publier.",
        )

    chapter.is_published = True
    if not project.is_published:
        project.is_published = True
    db.commit()
    db.refresh(chapter)
    return chapter


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES AUTEUR - MEDIA
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/author/project/chapters/{order}/media", response_model=list[schemas.MediaResponse])
def get_chapter_media(
    order: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    """Liste les médias d'un chapitre."""
    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)
    return chapter.medias


@app.post("/author/project/chapters/{order}/media", response_model=schemas.MediaResponse, status_code=201)
def add_chapter_media(
    order: int,
    media_data: schemas.MediaCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    
    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)

    if media_data.type not in ("image", "sound"):
        raise HTTPException(status_code=400, detail="Type invalide. Utilise 'image' ou 'sound'.")

    existing_media = chapter.medias
    images = [m for m in existing_media if m.type == "image"]
    sounds = [m for m in existing_media if m.type == "sound"]

    if media_data.type == "image" and len(images) >= 2:
        raise HTTPException(status_code=400, detail="Max 2 images par chapitre pour l'alpha.")
    if media_data.type == "sound" and len(sounds) >= 1:
        raise HTTPException(status_code=400, detail="Max 1 son par chapitre pour l'alpha.")

    new_media = models.Media(
        chapter_id = chapter.id,
        type       = media_data.type,
        url        = media_data.url,
        title      = media_data.title,
    )
    db.add(new_media)
    db.commit()
    db.refresh(new_media)
    return new_media


@app.delete("/author/project/chapters/{order}/media/{media_id}", status_code=204)
def delete_chapter_media(
    order: int,
    media_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):

    project = _get_author_project_or_404(current_user.id, db)
    chapter = _get_chapter_or_404(project.id, order, db)

    media = db.query(models.Media).filter(
        models.Media.id == media_id,
        models.Media.chapter_id == chapter.id,
    ).first()

    if not media:
        raise HTTPException(status_code=404, detail="Media introuvable.")

    db.delete(media)
    db.commit()

# ─────────────────────────────────────────────────────────────────────────────
# ROUTES VUES — incrémenter à chaque lecture
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/books/{slug}/chapters/{order}/view", status_code=201)
def record_view(slug: str, order: int, db: Session = Depends(get_db)):
    """Public — appelé automatiquement quand un lecteur ouvre un chapitre."""
    # On vérifie que le chapitre existe et est publié
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == book.id,
            models.Chapter.order == order,
            models.Chapter.is_published == True,
        )
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")

    # On ajoute simplement une ligne dans chapter_views
    view = models.ChapterView(chapter_id=chapter.id)
    db.add(view)
    db.commit()
    return {"message": "Vue enregistrée"}


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES ÉCHOS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/books/{slug}/chapters/{order}/echo", status_code=201)
def add_echo(
    slug: str,
    order: int,
    data: schemas.EchoCreate,
    db: Session = Depends(get_db),
):
    """Public — enregistre un clic sur un écho émotionnel."""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == book.id,
            models.Chapter.order == order,
            models.Chapter.is_published == True,
        )
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")

    echo = models.ChapterEcho(chapter_id=chapter.id, type=data.type)
    db.add(echo)
    db.commit()
    return {"message": "Écho enregistré", "type": data.type}


@app.get("/books/{slug}/chapters/{order}/echoes", response_model=schemas.EchoCountsResponse)
def get_echoes(slug: str, order: int, db: Session = Depends(get_db)):
    """Public — retourne les compteurs d'échos d'un chapitre."""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.order == order)
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")

    # On initialise tous les types à 0
    counts: dict[str, int] = {
        "emerveillement": 0,
        "resonance": 0,
        "intrigue": 0,
        "tristesse": 0,
        "frisson": 0,
    }
    # On compte les échos depuis la BDD et on remplit le dict
    echoes = db.query(models.ChapterEcho).filter(
        models.ChapterEcho.chapter_id == chapter.id
    ).all()
    for echo in echoes:
        if echo.type in counts:
            counts[echo.type] += 1

    total = sum(counts.values())
    return schemas.EchoCountsResponse(chapter_id=chapter.id, total=total, counts=counts)


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES COMMENTAIRES
# ─────────────────────────────────────────────────────────────────────────────

def _anonymize_email(email: str) -> str:
    """Transforme 'laure@gmail.com' en 'lau***@gmail.com' pour l'affichage."""
    if "@" not in email:
        return "Lecteur"
    local, domain = email.split("@", 1)
    visible = local[:3] if len(local) >= 3 else local
    return f"{visible}***@{domain}"


def _build_comment_response(comment: models.Comment) -> schemas.CommentResponse:
    """Construit un CommentResponse avec le label anonymisé et les réponses."""
    user_label = None
    if comment.user:
        if comment.is_author_reply:
            user_label = "✦ L'Auteur"
        else:
            user_label = _anonymize_email(comment.user.email)

    return schemas.CommentResponse(
        id=comment.id,
        chapter_id=comment.chapter_id,
        user_id=comment.user_id,
        user_label=user_label,
        parent_id=comment.parent_id,
        content=comment.content,
        is_author_reply=comment.is_author_reply,
        created_at=comment.created_at,
        # On construit récursivement les réponses
        replies=[_build_comment_response(r) for r in comment.replies],
    )


@app.get("/books/{slug}/chapters/{order}/comments", response_model=list[schemas.CommentResponse])
def get_comments(slug: str, order: int, db: Session = Depends(get_db)):
    """Public — retourne les commentaires racine avec leurs réponses."""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(models.Chapter.book_id == book.id, models.Chapter.order == order)
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")

    # Seulement les commentaires racine (parent_id = None)
    root_comments = (
        db.query(models.Comment)
        .filter(
            models.Comment.chapter_id == chapter.id,
            models.Comment.parent_id == None,
        )
        .order_by(models.Comment.created_at.asc())
        .all()
    )
    return [_build_comment_response(c) for c in root_comments]


@app.post("/books/{slug}/chapters/{order}/comments", response_model=schemas.CommentResponse, status_code=201)
def add_comment(
    slug: str,
    order: int,
    data: schemas.CommentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Authentifié — lecteur ou auteur peut commenter."""
    book = db.query(models.Book).filter(models.Book.slug == slug).first()
    if not book:
        raise HTTPException(status_code=404, detail="Livre non trouvé")
    chapter = (
        db.query(models.Chapter)
        .filter(
            models.Chapter.book_id == book.id,
            models.Chapter.order == order,
            models.Chapter.is_published == True,
        )
        .first()
    )
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapitre non trouvé")

    # Si parent_id fourni, vérifier que ce commentaire existe
    if data.parent_id is not None:
        parent = db.query(models.Comment).filter(
            models.Comment.id == data.parent_id,
            models.Comment.chapter_id == chapter.id,
        ).first()
        if not parent:
            raise HTTPException(status_code=404, detail="Commentaire parent introuvable.")

    # Est-ce que c'est l'auteur du livre qui répond ?
    is_author_reply = (book.user_id == current_user.id)

    new_comment = models.Comment(
        chapter_id=chapter.id,
        user_id=current_user.id,
        parent_id=data.parent_id,
        content=data.content,
        is_author_reply=is_author_reply,
    )
    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)
    return _build_comment_response(new_comment)


# ─────────────────────────────────────────────────────────────────────────────
# ROUTE STATS AUTEUR — dashboard uniquement
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/author/project/stats", response_model=schemas.ProjectStatsResponse)
def get_project_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    """Auteur uniquement — statistiques de vues et d'échos par chapitre."""
    project = db.query(models.Book).filter(models.Book.user_id == current_user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Aucun projet trouvé.")

    chapters_stats = []
    total_views = 0
    total_echoes = 0

    for chapter in project.chapters:
        # Compter les vues de ce chapitre
        view_count = db.query(models.ChapterView).filter(
            models.ChapterView.chapter_id == chapter.id
        ).count()

        # Compter les échos de ce chapitre
        echo_total = db.query(models.ChapterEcho).filter(
            models.ChapterEcho.chapter_id == chapter.id
        ).count()

        total_views += view_count
        total_echoes += echo_total

        chapters_stats.append(schemas.ChapterStatsItem(
            chapter_id=chapter.id,
            order=chapter.order,
            title=chapter.title,
            view_count=view_count,
            echo_total=echo_total,
        ))

    return schemas.ProjectStatsResponse(
        total_views=total_views,
        total_echoes=total_echoes,
        chapters=chapters_stats,
    )

# ─────────────────────────────────────────────────────────────────────────────
# ROUTES AUDIO (Génératiuon d'audio par chapitre, protégées auteur uniquement)
# ─────────────────────────────────────────────────────────────────────────────
PENDING = "pending:"  # évite une migration : l'id de tâche est rangé dans url


@app.post("/audio/generate", status_code=202)
async def generate_chapter_audio(
    request: schemas.AudioRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    """Lance la génération et répond tout de suite avec un id de tâche."""
    count = db.query(models.GeneratedAudio).filter(
        models.GeneratedAudio.user_id == current_user.id
    ).count()
    if count >= 5:
        raise HTTPException(status_code=429, detail=f"Quota atteint : {count}/5 audios.")
    _require_own_chapter(current_user.id, request.chapter_id, db)

    task_id = await get_audio_provider().start(request.prompt)
    db.add(models.GeneratedAudio(
        user_id=current_user.id,
        chapter_id=request.chapter_id,
        prompt=request.prompt,
        url=PENDING + task_id,
    ))
    db.commit()
    return {"task_id": task_id}


@app.get("/audio/status/{task_id}")
async def get_audio_status(
    task_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_auteur),
):
    row = db.query(models.GeneratedAudio).filter(
        models.GeneratedAudio.user_id == current_user.id,
        models.GeneratedAudio.url == PENDING + task_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Génération introuvable.")

    result = await get_audio_provider().status(task_id)
    if result.state == "failed":
        db.delete(row)  # un échec ne consomme pas le quota
        db.commit()
        return {"state": "failed"}
    if result.state == "pending":
        return {"state": "pending"}

    chapter = _require_own_chapter(current_user.id, row.chapter_id, db)
    audio = await storage.download(result.audio_url)
    row.url = chapter.sound_url = await storage.upload(audio, "video")
    db.commit()
    return {"state": "done", "url": row.url}


# ─────────────────────────────────────────────────────────────────────────────
# ROUTE QUESTIONNAIRE — soumission publique
# ─────────────────────────────────────────────────────────────────────────────
 
@app.post("/questionnaire", response_model=schemas.QuestionnaireOut, status_code=201)
async def submit_questionnaire(
    data: schemas.QuestionnaireCreate,
    db: Session = Depends(get_db),
):
    """
    Public — reçoit les réponses du questionnaire et les persiste en BDD.
    Envoie aussi un email de notification à l'admin.
    """
    # Convertit les listes en chaînes CSV pour stockage simple
    entry = models.QuestionnaireResponse(
        profil            = data.profil,
        plateformes       = ", ".join(data.plateformes)  if data.plateformes  else None,
        frustrations      = ", ".join(data.frustrations) if data.frustrations else None,
        rapport_ia        = data.rapport_ia,
        feature_cle       = data.feature_cle,
        experience_ideale = data.experience_ideale,
        budget            = data.budget,
        note              = data.note,
        email             = data.email or None,
        message           = data.message or None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
 
    # ── Notification email admin (optionnel — ne bloque pas la réponse) ──────
    try:
        admin_email = os.getenv("MAIL_FROM")
        if admin_email:
            body_lines = [
                f"<h2>Nouvelle réponse au questionnaire #{entry.id}</h2>",
                f"<p><b>Profil :</b> {entry.profil or '—'}</p>",
                f"<p><b>Plateformes :</b> {entry.plateformes or '—'}</p>",
                f"<p><b>Frustrations :</b> {entry.frustrations or '—'}</p>",
                f"<p><b>Rapport IA :</b> {entry.rapport_ia or '—'}</p>",
                f"<p><b>Feature clé :</b> {entry.feature_cle or '—'}</p>",
                f"<p><b>Expérience idéale :</b> {entry.experience_ideale or '—'}</p>",
                f"<p><b>Budget :</b> {entry.budget or '—'}</p>",
                f"<p><b>Note :</b> {'⭐' * (entry.note or 0)} ({entry.note or '—'}/5)</p>",
                f"<p><b>Email contact :</b> {entry.email or '—'}</p>",
                f"<p><b>Message libre :</b> {entry.message or '—'}</p>",
            ]
            message = MessageSchema(
                subject=f"✦ Nouveau répondant questionnaire Immers'Write #{entry.id}",
                recipients=[admin_email],
                body="".join(body_lines),
                subtype="html",
            )
            fm = FastMail(conf)
            await fm.send_message(message)
    except Exception:
        pass  # L'email échoue silencieusement, la réponse est quand même sauvegardée
 
    return entry
 
 
@app.get("/admin/questionnaire", response_model=list[schemas.QuestionnaireOut])
def list_questionnaire_responses(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_auteur),
):
    """Auteur uniquement — liste toutes les réponses au questionnaire."""
    return (
        db.query(models.QuestionnaireResponse)
        .order_by(models.QuestionnaireResponse.created_at.desc())
        .all()
    )