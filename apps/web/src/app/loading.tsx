export default function Loading() {
  return <main id="main-content" className="public-wrap guard-view" tabIndex={-1} aria-busy="true">
    <p role="status">Loading page…</p>
  </main>;
}
