// Temporary: replaced by the real Overview (step 4) and Evaluation (step 5) pages.
export default function Placeholder({ title }: { title: string }) {
  return (
    <section className="page">
      <h1>{title}</h1>
      <p className="muted">This page is being built.</p>
    </section>
  );
}
