/* Anleitung zur Schnittstelle (nur Tourakel, 1.0.0): Prompt für den Chatbot kopieren. */
(function () {
  const knopf = document.getElementById("ks-prompt-copy"), text = document.getElementById("ks-prompt"), msg = document.getElementById("ks-prompt-msg");
  if (!knopf) return;
  knopf.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text.textContent);
      msg.textContent = "Kopiert. Jetzt im Chatbot einfügen.";
    } catch {   // ohne HTTPS oder Erlaubnis: aufklappen und markieren
      text.closest("details").open = true;
      getSelection().selectAllChildren(text);
      msg.textContent = "Bitte von Hand kopieren, der Text ist markiert.";
    }
  });
})();
