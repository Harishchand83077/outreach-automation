// Application basics (ADR-087): the answers nearly every form asks for, typed once.
//
// Why this exists: the answer bank only offers answers you approved, and it began empty, so almost
// every field on a real form came back "needs you". Anything typed here is stored as approved
// (you wrote it), under the wording forms actually use. A blank field stores nothing and still says
// "needs you". Nothing is guessed from your resume or profile.

import { useEffect, useState } from "react";

import { putJson } from "./api";
import { useLoad } from "./useLoad";

export default function Basics({ onError, onToast }) {
  const basics = useLoad("/profile/basics", onError);
  const [values, setValues] = useState({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!basics.data) return;
    setValues(Object.fromEntries(basics.data.fields.map((field) => [field.key, field.value])));
  }, [basics.data]);

  const save = () => {
    setBusy(true);
    putJson("/profile/basics", { json: { values } })
      .then((body) => {
        onToast?.(`Saved. ${body.written} answer(s) are now offered on forms.`);
        basics.reload();
      })
      .catch(onError)
      .finally(() => setBusy(false));
  };

  if (!basics.data) return null;
  return (
    <section className="card">
      <h2>Application basics</h2>
      <p className="muted">
        Typed once, offered on every application form by the extension and by your connected Claude.
        Leave a field blank and it will say "needs you" rather than guess.
      </p>
      <div className="form-grid">
        {basics.data.fields.map((field) => (
          <label key={field.key}>
            {field.label}
            <input
              type="text"
              value={values[field.key] ?? ""}
              placeholder={field.hint}
              onChange={(event) => setValues({ ...values, [field.key]: event.target.value })}
            />
          </label>
        ))}
      </div>
      <button type="button" disabled={busy} onClick={save}>
        Save basics
      </button>
    </section>
  );
}
