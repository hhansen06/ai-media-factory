import { useCallback, useEffect, useState } from "react";
import { api, ApiError, getKey, setKey, type Job, type Me, type Model, type ParamSpec } from "./api";

const TYPES: { id: Model["type"]; label: string }[] = [
  { id: "image", label: "Bild" },
  { id: "video", label: "Video" },
  { id: "tts", label: "Sprache" },
  { id: "music", label: "Musik" },
];

function Login({ onDone }: { onDone: () => void }) {
  const [key, setK] = useState("");
  const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setKey(key.trim());
    try { await api.me(); onDone(); } catch { setKey(""); setErr("API-Key ungültig"); }
  };
  return (
    <form className="card login" onSubmit={submit}>
      <h1>Media Factory</h1>
      <input type="password" placeholder="API-Key" value={key} onChange={(e) => setK(e.target.value)} autoFocus />
      <button>Anmelden</button>
      {err && <p className="err">{err}</p>}
    </form>
  );
}

function Field({ name, spec, value, onChange }: { name: string; spec: ParamSpec; value: unknown; onChange: (v: unknown) => void }) {
  const label = spec.label ?? name;
  const common = { id: name };
  let input;
  if (spec.type === "enum") {
    input = (
      <select {...common} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
        {spec.options!.map((o) => <option key={o}>{o}</option>)}
      </select>
    );
  } else if (spec.type === "string") {
    input = spec.multiline ? (
      <textarea {...common} rows={4} maxLength={spec.max_length} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
    ) : (
      <input {...common} maxLength={spec.max_length} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
    );
  } else if (spec.type === "boolean") {
    input = <input {...common} type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />;
  } else {
    input = (
      <input
        {...common} type="number" min={spec.min} max={spec.max} step={spec.step ?? (spec.type === "integer" ? 1 : "any")}
        value={value === null || value === undefined ? "" : String(value)}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
      />
    );
  }
  return <label className="field"><span>{label}{spec.required && " *"}</span>{input}</label>;
}

function Generator({ models, type, onSubmitted }: { models: Model[]; type: Model["type"]; onSubmitted: () => void }) {
  const options = models.filter((m) => m.type === type);
  const [modelId, setModelId] = useState(options[0]?.id ?? "");
  const model = options.find((m) => m.id === modelId) ?? options[0];
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setModelId(options[0]?.id ?? "");
  }, [type]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (model) setValues(Object.fromEntries(Object.entries(model.params).map(([k, s]) => [k, s.default ?? ""])));
  }, [model?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!model) return <div className="card">Kein Modell für diesen Typ konfiguriert.</div>;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const params = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== "" && v !== null));
      await api.create(model.id, params);
      onSubmitted();
    } catch (ex) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    } finally { setBusy(false); }
  };

  return (
    <form className="card" onSubmit={submit}>
      {options.length > 1 && (
        <label className="field"><span>Modell</span>
          <select value={model.id} onChange={(e) => setModelId(e.target.value)}>
            {options.map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
          </select>
        </label>
      )}
      {Object.entries(model.params).map(([k, s]) => (
        <Field key={k} name={k} spec={s} value={values[k]} onChange={(v) => setValues((p) => ({ ...p, [k]: v }))} />
      ))}
      <button disabled={busy}>{busy ? "Sende…" : "Generieren"}</button>
      {err && <p className="err">{err}</p>}
    </form>
  );
}

function Asset({ job }: { job: Job }) {
  if (!job.asset_url || !job.asset_mime) return null;
  if (job.asset_mime.startsWith("video/")) return <video src={job.asset_url} controls loop />;
  if (job.asset_mime.startsWith("audio/")) return <audio src={job.asset_url} controls />;
  return <a href={job.asset_url} target="_blank" rel="noreferrer"><img src={job.asset_url} alt={String(job.params.prompt ?? "")} /></a>;
}

function JobCard({ job, onCancel }: { job: Job; onCancel: () => void }) {
  const text = String(job.params.prompt ?? job.params.text ?? "");
  const active = job.status === "queued" || job.status === "running";
  return (
    <div className={`job ${job.status}`}>
      <Asset job={job} />
      <div className="meta">
        <p className="prompt" title={text}>{text}</p>
        <small>{job.model} · {job.status}{job.status === "succeeded" ? ` · ${job.gpu_seconds}s` : ""}{job.params.seed != null ? ` · seed ${job.params.seed}` : ""}</small>
        {active && <progress value={job.progress} max={1} />}
        {active && <small>{job.message}</small>}
        {job.error && <small className="err">{job.error}</small>}
        {active && <button className="link" onClick={onCancel}>Abbrechen</button>}
      </div>
    </div>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getKey()));
  const [models, setModels] = useState<Model[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [me, setMe] = useState<Me | null>(null);
  const [tab, setTab] = useState<Model["type"]>("image");

  const logout = () => { setKey(""); setAuthed(false); };
  const refresh = useCallback(async () => {
    try {
      const [j, m] = await Promise.all([api.jobs(), api.me()]);
      setJobs(j); setMe(m);
    } catch (e) { if (e instanceof ApiError && e.status === 401) logout(); }
  }, []);

  useEffect(() => {
    if (!authed) return;
    api.models().then(setModels).catch(() => logout());
    refresh();
  }, [authed, refresh]);

  useEffect(() => {
    if (!authed) return;
    const busy = jobs.some((j) => j.status === "queued" || j.status === "running");
    const t = setInterval(refresh, busy ? 1500 : 8000);
    return () => clearInterval(t);
  }, [authed, jobs, refresh]);

  if (!authed) return <Login onDone={() => setAuthed(true)} />;

  return (
    <div className="app">
      <header>
        <h1>Media Factory</h1>
        <nav>
          {TYPES.map((t) => (
            <button key={t.id} className={tab === t.id ? "tab active" : "tab"} onClick={() => setTab(t.id)}>{t.label}</button>
          ))}
        </nav>
        <div className="user">
          {me && <small>{me.name} · {me.jobs_today}/{me.daily_jobs_quota} Jobs · {Math.round(me.gpu_seconds_today)}/{me.daily_gpu_seconds_quota}s GPU</small>}
          <button className="link" onClick={logout}>Abmelden</button>
        </div>
      </header>
      <main>
        <section><Generator models={models} type={tab} onSubmitted={refresh} /></section>
        <section className="gallery">
          {jobs.length === 0 && <p className="empty">Noch keine Jobs.</p>}
          {jobs.map((j) => <JobCard key={j.id} job={j} onCancel={() => api.cancel(j.id).then(refresh)} />)}
        </section>
      </main>
    </div>
  );
}
