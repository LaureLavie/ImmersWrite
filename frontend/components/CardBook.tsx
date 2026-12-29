"use client";

import { useRef } from "react";
import Image from "next/image";
import Link from "next/link";
import "@/styles/cardbook.css";

interface CardBookProps {
  src: string | null;
  title: string;
  description: string | null;
  link: string;
}

export default function CardBook({ src, title, description, link }: CardBookProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cover = src?.trim();
  const open = () => dialogRef.current?.showModal();
  const close = () => dialogRef.current?.close();

  return (
    <article className="book-card">
      {/* Clic sur le livre : ouvre le synopsis */}
      <button type="button" className="book-card-trigger" onClick={open} aria-haspopup="dialog">
        <span className="book-card-cover">
          {cover ? (
            <Image src={cover} alt="" fill sizes="(max-width: 768px) 45vw, 220px" />
          ) : (
            <span aria-hidden="true">✦</span>
          )}
        </span>
        <span className="book-card-title">{title}</span>
      </button>

      <Link href={link} className="book-card-cta">Entrer dans l'histoire</Link>

      {/* Échap ferme la fenêtre ; un clic à côté aussi */}
      <dialog
        ref={dialogRef}
        className="synopsis"
        aria-label={`Synopsis de ${title}`}
        onClick={(e) => e.target === e.currentTarget && close()}
      >
        <div className="synopsis-body">
          <button type="button" className="synopsis-close" onClick={close} aria-label="Fermer">✕</button>
          <h2>{title}</h2>
          <p>{description || "Le synopsis arrive bientôt."}</p>
          <Link href={link} className="book-card-cta">Entrer dans l'histoire</Link>
        </div>
      </dialog>
    </article>
  );
}
