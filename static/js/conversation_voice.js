(() => {
  const input = document.getElementById("id_text");
  const dictateButton = document.getElementById("voice-toggle");
  const installButton = document.getElementById("voice-install");
  const status = document.getElementById("voice-status");
  if (!input || !dictateButton || !installButton || !status) return;

  const SpeechRecognition = window.SpeechRecognition;
  const languageOptions = { langs: ["pt-BR"], processLocally: true, quality: "dictation" };
  let recognition = null;
  let listening = false;

  const explainLocalOnly = () => {
    status.textContent = "O ditado local não está disponível neste navegador ou dispositivo. O áudio não será enviado para reconhecimento online.";
    dictateButton.disabled = true;
    installButton.hidden = true;
  };

  if (!SpeechRecognition || typeof SpeechRecognition.available !== "function" || typeof SpeechRecognition.install !== "function") {
    explainLocalOnly();
    return;
  }

  async function checkLanguagePack() {
    try {
      const availability = await SpeechRecognition.available(languageOptions);
      if (availability === "available") {
        dictateButton.disabled = false;
        installButton.hidden = true;
        status.textContent = "Ditado em português processado no seu dispositivo.";
      } else if (availability === "downloadable" || availability === "downloading") {
        dictateButton.disabled = true;
        installButton.hidden = false;
        status.textContent = "Baixe o pacote de idioma pt-BR para ditado local. Ele não contém nem envia suas gravações.";
      } else {
        explainLocalOnly();
      }
    } catch (_) {
      explainLocalOnly();
    }
  }

  installButton.addEventListener("click", async () => {
    installButton.disabled = true;
    status.textContent = "Baixando o pacote pt-BR no navegador…";
    try {
      const installed = await SpeechRecognition.install(languageOptions);
      if (installed) {
        status.textContent = "Pacote de português instalado no dispositivo. O ditado está pronto.";
        await checkLanguagePack();
      } else {
        status.textContent = "Não foi possível instalar o pacote local. O áudio não será enviado para um serviço online.";
        installButton.disabled = false;
      }
    } catch (_) {
      status.textContent = "O navegador bloqueou a instalação do pacote local. Nenhum áudio foi enviado.";
      installButton.disabled = false;
    }
  });

  dictateButton.addEventListener("click", () => {
    if (listening && recognition) {
      recognition.stop();
      return;
    }

    try {
      recognition = new SpeechRecognition();
      if (!("processLocally" in recognition)) {
        explainLocalOnly();
        return;
      }
      recognition.lang = "pt-BR";
      recognition.processLocally = true;
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        listening = true;
        dictateButton.textContent = "Parar ditado";
        status.textContent = "Ouvindo no dispositivo. Diga uma receita ou despesa e aguarde a transcrição.";
      };
      recognition.onresult = (event) => {
        const transcript = Array.from(event.results)
          .filter((result) => result.isFinal)
          .map((result) => result[0].transcript.trim())
          .filter(Boolean)
          .join(" ");
        if (!transcript) return;
        const previous = input.value.trim();
        input.value = previous ? `${previous} ${transcript}` : transcript;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        status.textContent = "Transcrição local inserida. Revise o texto e gere a prévia.";
      };
      recognition.onerror = (event) => {
        if (event.error === "not-allowed" || event.error === "service-not-allowed") {
          status.textContent = "O navegador não permitiu o microfone ou o ditado local. O áudio não será enviado a outro serviço.";
        } else if (event.error === "language-not-supported") {
          explainLocalOnly();
        } else {
          status.textContent = "Não consegui transcrever localmente. Você pode escrever a frase no campo.";
        }
      };
      recognition.onend = () => {
        listening = false;
        dictateButton.textContent = "🎙 Ditar";
      };
      recognition.start();
    } catch (_) {
      listening = false;
      dictateButton.textContent = "🎙 Ditar";
      status.textContent = "Não foi possível iniciar o ditado local neste dispositivo.";
    }
  });

  checkLanguagePack();
})();
