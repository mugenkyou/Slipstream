import { useState } from "react";
import { api } from "../api.js";
import { List, useChats } from "../Chats.jsx";
import { Page } from "../ui.jsx";

export default function ChatsPage({ go }) {
  const [data] = useChats();
  const [error, setError] = useState("");
  const open = async (path) => {
    try { await api(path, { method: "POST" }); window.dispatchEvent(new Event("slipstream:chat")); go("talk"); } catch (e) { setError(e.message); }
  };
  return (
    <Page title="Chats" sub="Your conversations. The one you open continues on every device."
      action={<button type="button" className="chip primary" onClick={() => open("/api/v1/chats")}>New chat</button>}>
      {error && <p className="err" role="alert">Couldn’t open it: {error}</p>}
      <section className="panel chatspage" role="listbox" aria-label="Your chats"><List data={data} onOpen={(id) => open(`/api/v1/chats/${id}/open`)} /></section>
    </Page>
  );
}
