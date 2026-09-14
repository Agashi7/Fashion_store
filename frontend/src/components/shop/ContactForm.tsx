"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api/error-message";
import { submitContactMessage } from "@/lib/api/contact";

export function ContactForm() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [message, setMessage] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setIsSubmitting(true);
    setError(null);
    try {
      await submitContactMessage({ name, email, phone: phone.trim() || null, message });
      setSent(true);
    } catch (err) {
      setError(errorMessage(err, "Could not send your message — please try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (sent) {
    return (
      <div className="rounded-lg border border-line bg-surface p-6 text-sm">
        <p className="font-serif text-xl font-semibold text-ink">Message sent</p>
        <p className="mt-2 text-ink-soft">
          Thanks, {name.trim().split(" ")[0] || "there"} — we&apos;ll get back to you at {email} soon.
        </p>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Name<span className="text-danger"> *</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
        />
      </label>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Phone number
          <input
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="Optional"
            className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Email address<span className="text-danger"> *</span>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
          />
        </label>
      </div>

      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Message<span className="text-danger"> *</span>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          required
          rows={6}
          placeholder="Enter your message…"
          className="resize-none rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
        />
      </label>

      {error && <p className="text-sm text-danger">{error}</p>}

      <button
        type="submit"
        disabled={isSubmitting || !name.trim() || !email.trim() || !message.trim()}
        className="self-start rounded-md bg-accent px-6 py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
      >
        {isSubmitting ? "Sending…" : "Submit"}
      </button>
    </form>
  );
}
