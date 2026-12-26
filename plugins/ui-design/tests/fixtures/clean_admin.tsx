import React from "react";
import { Mail, Settings } from "lucide-react";

type Member = {
  id: string;
  name: string;
  status: "active" | "expired";
};

export function MembersAdminPage({ members }: { members: Member[] }) {
  return (
    <main className="mx-auto max-w-4xl px-6 py-8">
      <header className="flex items-center justify-between border-b border-neutral-200 pb-4">
        <h1 className="text-xl font-semibold text-neutral-900">メンバー管理</h1>
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800"
        >
          <Mail className="h-4 w-4" aria-hidden="true" />
          招待メールを送る
        </button>
      </header>

      <nav className="mt-4 flex gap-4 border-b border-neutral-200 text-sm">
        <a href="/members" className="border-l-2 border-neutral-900 px-3 py-2 font-medium text-neutral-900">
          一覧
        </a>
        <a href="/settings" className="inline-flex items-center gap-1.5 px-3 py-2 font-medium text-neutral-600 hover:bg-neutral-100">
          <Settings className="h-4 w-4" aria-hidden="true" />
          通知設定
        </a>
      </nav>

      <section className="mt-6">
        <h2 className="text-base font-medium text-neutral-900">登録メンバー</h2>
        <ul className="mt-3 divide-y divide-neutral-200 rounded-md border border-neutral-200 bg-white">
          {members.map((m) => (
            <li key={m.id}>
              <a
                href={`/members/${m.id}`}
                className="flex items-center justify-between px-4 py-3 text-sm hover:bg-neutral-50"
              >
                <span className="font-medium text-neutral-900">{m.name}</span>
                {m.status === "expired" ? (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
                    招待期限切れ
                  </span>
                ) : (
                  <span className="text-xs text-neutral-500">参加済み</span>
                )}
              </a>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
