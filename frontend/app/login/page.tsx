"use client";

import { useState, Suspense} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Image from "next/image";
import LogoIW from "../../public/LogoIW.svg";
import { saveAuthToken } from "@/lib/auth/cookies";
import PasswordInput from "@/components/PasswordInput";
import Footer from "@/components/Footer";
import QuestionnaireCallout from "@/components/QuestionnaireCallout";
import "@/styles/global.css";
import "@/styles/auth.css";
import "@/styles/responsive.css";
import Link from "next/link";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [formData, setFormData] = useState({
    email: "",
    password: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(false);

  const notice = ({
    confirmed: "Compte confirmé, tu peux te connecter.",
    reset: "Mot de passe mis à jour, connecte-toi.",
  } as Record<string, string>)[searchParams.get("message") ?? ""];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrors({});
    setIsLoading(true);

    const newErrors: Record<string, string> = {};

    if (!formData.email) {
      newErrors.email = "L'email est requis";
    } else if (!/\S+@\S+\.\S+/.test(formData.email)) {
      newErrors.email = "L'email n'est pas valide";
    }

    if (!formData.password) {
      newErrors.password = "Le mot de passe est requis";
    } else if (formData.password.length < 8) {
      newErrors.password = "Le mot de passe doit contenir au moins 8 caractères";
    }
    
    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors);
      setIsLoading(false);
      return;
    }

    try {
      const API = process.env.NEXT_PUBLIC_API_URL;
      const response = await fetch(`${API}/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: formData.email, password: formData.password }),
      });      

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || "Email ou Mot de passe incorrect");
      }

      const data = await response.json();
      saveAuthToken(data.access_token, data.role);

      const redirectTo = searchParams.get("redirect");
      if (redirectTo && /^\/(?![\/\\])/.test(redirectTo)) {
        router.push(redirectTo);
      } else if (data.role === "auteur") {
        router.push("/dashboard");
      } else if (data.role === "lecteur") {
        router.push("/");
      } else {
        router.push("/");
      }
    } catch (error) {
      setErrors({
        general: error instanceof Error ? error.message : "Une erreur est survenue",
      });
      setIsLoading(false);
    }
  };


  return (
    <div className="container">
      <div className="left-container">
        <div className="logo-section ">
        {/* Logo */}
          <Link className="LogoIW" href="/">
            <Image src={LogoIW} alt="Logo Immers'Write" loading="eager"/>
          </Link>
        {/* Tagline */}
          <div className="tagline">            
            <p>
              where words become worlds
            </p>
          </div>
          <QuestionnaireCallout />
      </div>

      </div>
      <div className="right-container">
        {/* Card */}
        <div className="card">
          <h1>Franchir le seuil</h1>
          {notice && <p className="success" role="status">{notice}</p>}

          <form onSubmit={handleSubmit}>
            <label htmlFor="email">Votre Email</label>
            <input
              id="email"
                type="email"
                placeholder="votre@email.com"
                className="input"
                value={formData.email}
                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                disabled={isLoading}
              />
              {errors.email && (
                <p>{errors.email}</p>
              )}
            

            {/* Password Input */}
            <label htmlFor="password">Votre Mot de Passe</label>
            <PasswordInput
                autoComplete="current-password"
              id="password"
                
                placeholder="********"
                className="input"
                value={formData.password}
                onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                disabled={isLoading}
              />          
            {errors.password && <p className="error">{errors.password}</p>}

            {/* General error message */}
            {errors.general && (
              <div className="errors">
                <p>{errors.general}</p>
              </div>
            )}

            {/* Submit button */}
            <div className="button-container">
            <button
              type="submit"
              disabled={isLoading}
              className="btn-gold"
            >
              {isLoading ? "connexion en cours..." : "Entrez dans l'univers"}
            </button>
            </div>
          </form>

          {/* Footer link */}
          <div className="footer_link">
            <p>
              Première fois ici ?{" "}
              <a href="/register" className="link">
                Rejoindre l'aventure
              </a>
            </p>
            <p>
              <a href="/forgot-password" className="link">Mot de passe oublié ?</a>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}




export default function LoginPageRoute() {
  return (
    <>
      <Suspense fallback={<div>Chargement...</div>}>
        <LoginForm />
      </Suspense>
      <Footer />
    </>
  );
}
