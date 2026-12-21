import Link from "next/link";
import "@/styles/auth.css";

export default function QuestionnaireCallout() {
  return (
    <aside className="discover">
      <p className="discover-title">Tu découvres Immers'Write ?</p>
      <p>Aperçois ce qui t'attend et dis-nous ce que tu en espères, sans créer de compte.</p>
      <Link href="/questionnaire" className="btn-gold">Ouvrir le questionnaire</Link>
    </aside>
  );
}
