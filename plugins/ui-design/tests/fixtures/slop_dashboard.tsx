import React from "react";

export function SlopDashboard() {
  return (
    <div className="p-6">
      <nav>
        <a href="/home">🚀 ダッシュボード</a>
      </nav>

      <div className="border-l-4 border-indigo-500 rounded-lg p-4">
        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs">正常</span>
        <span className="h-2 w-2 rounded-full bg-green-500 animate-ping" />
        <p>+28.4% 先月比</p>
      </div>

      <a href="/settings" className="px-3 py-2 hover:font-bold">設定</a>

      <Modal open={true}>
        <button type="button">OK</button>
        <ConfirmModal open={true}>
          <button type="button">送信</button>
        </ConfirmModal>
      </Modal>
    </div>
  );
}
