"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api/error-message";
import { submitContactMessage } from "@/lib/api/contact";
import { useT } from "@/lib/i18n/LangProvider";

export function ContactForm() {
  const t = useT();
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
      setError(errorMessage(err, t("contact.err_send")));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (sent) {
    return (
      <div className="rounded-lg border border-line bg-surface p-6 text-sm">
        <p className="font-serif text-xl font-semibold text-ink">{t("contact.sent_title")}</p>
        <p className="mt-2 text-ink-soft">
          {t("contact.sent_body", { name: name.trim().split(" ")[0] || t("contact.sent_there"), email })}
        </p>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        <span>{t("contact.name")}<span className="text-danger" aria-hidden="true"> *</span></span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
        />
      </label>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          {t("contact.phone")}
          <input
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder={t("contact.optional")}
            className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          <span>{t("contact.email")}<span className="text-danger" aria-hidden="true"> *</span></span>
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
        <span>{t("contact.message")}<span className="text-danger" aria-hidden="true"> *</span></span>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          required
          rows={6}
          placeholder={t("contact.message_placeholder")}
          className="resize-none rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
        />
      </label>

      {error && <p className="text-sm text-danger">{error}</p>}

      <button
        type="submit"
        disabled={isSubmitting || !name.trim() || !email.trim() || !message.trim()}
        className="self-start rounded-md bg-accent px-6 py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
      >
        {isSubmitting ? t("contact.sending") : t("contact.submit")}
      </button>
    </form>
  );
}
