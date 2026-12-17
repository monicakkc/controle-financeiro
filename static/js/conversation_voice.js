(() => {
  const input = document.getElementById("id_text");
  const dictateButton = document.getElementById("voice-toggle");
  const installButton = document.getElementById("voice-install");
  const status = document.getElementById("voice-status");
  if (!input || !dictateButton || !installButton || !status) return;

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const hasGetUserMedia = !!(
    navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function"
  );
  const languageOptions = { langs: ["pt-BR"], processLocally: true, quality: "dictation" };
  let recognition = null;
  let listening = false;
  let localMode = false;
  let mediaStream = null;

  const setStatus = (message) => {
    status.textContent = message;
  };

  const stopMediaTracks = () => {
    if (mediaStream) {
      mediaStream.getTracks().forEach((track) => track.stop());
      mediaStream = null;
    }
  };

  if (!SpeechRecognition) {
    dictateButton.disabled = true;
    installButton.hidden = true;
    setStatus(
      "Este navegador não tem reconhecimento de voz. Abra o sistema no Chrome ou Edge " +
      "atualizados para ditar; escrever o texto continua disponível."
    );
    return;
  }

  const resetDictateButton = () => {
    dictateButton.textContent = "🎙";
    dictateButton.setAttribute("aria-label", "Ditar");
    dictateButton.title = "Ditar";
    dictateButton.disabled = false;
  };

  // O botão já nasce habilitado: é o clique que pede a permissão do microfone.
  dictateButton.disabled = false;
  setStatus(
    hasGetUserMedia
      ? "Toque no botão do microfone e permita o acesso ao microfone deste dispositivo."
      : "Toque no botão do microfone para usar o reconhecimento de voz do navegador."
  );

  async function checkLocalPack() {
    if (typeof SpeechRecognition.available !== "function") return;
    try {
      const availability = await SpeechRecognition.available(languageOptions);
      if (availability === "available") {
        localMode = true;
        installButton.hidden = true;
        setStatus("Pacote local pt-BR pronto. Toque no botão do microfone e permita o microfone deste dispositivo.");
      } else if (availability === "downloadable" || availability === "downloading") {
        installButton.hidden = false;
        setStatus(
          "Opcional: baixe o pacote pt-BR para transcrever no próprio aparelho, ou toque em " +
          "Ditar e permita o microfone para usar o reconhecimento de voz do navegador."
        );
      }
    } catch (_) {
      // Sem pacote local, o ditado segue pelo reconhecimento padrão do navegador.
    }
  }

  installButton.addEventListener("click", async () => {
    installButton.disabled = true;
    setStatus("Baixando o pacote pt-BR no navegador…");
    try {
      const installed = await SpeechRecognition.install(languageOptions);
      if (installed) {
        setStatus("Pacote de português instalado no dispositivo. Toque no botão do microfone quando quiser lançar.");
        await checkLocalPack();
      } else {
        setStatus("Não foi possível instalar o pacote local. Você ainda pode tocar no botão do microfone e permitir o microfone.");
        installButton.disabled = false;
      }
    } catch (_) {
      setStatus("O navegador bloqueou a instalação do pacote local. Você ainda pode tocar no botão do microfone e permitir o microfone.");
      installButton.disabled = false;
    }
  });

  async function requestMicrophone() {
    if (!hasGetUserMedia) return true;
    dictateButton.disabled = true;
    setStatus("Pedindo permissão do microfone neste dispositivo…");
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // Permissão concedida: libera o aparelho para o reconhecimento usar o microfone.
      stopMediaTracks();
      return true;
    } catch (error) {
      dictateButton.disabled = false;
      if (error && (error.name === "NotAllowedError" || error.name === "SecurityError")) {
        setStatus(
          "Microfone negado. Permita o acesso nas configurações do site (cadeado na barra de " +
          "endereços) e toque no botão do microfone de novo."
        );
      } else if (error && error.name === "NotFoundError") {
        setStatus("Nenhum microfone foi encontrado neste dispositivo. Conecte um microfone e toque no botão do microfone de novo.");
      } else {
        setStatus("Não foi possível acessar o microfone neste dispositivo. Confira as permissões do navegador e tente de novo.");
      }
      return false;
    }
  }

  dictateButton.addEventListener("click", async () => {
    if (listening && recognition) {
      recognition.stop();
      return;
    }
    const allowed = await requestMicrophone();
    if (!allowed) return;
    dictateButton.disabled = false;

    try {
      recognition = new SpeechRecognition();
      const useLocal = localMode && "processLocally" in recognition;
      if (useLocal) {
        recognition.processLocally = true;
      }
      recognition.lang = "pt-BR";
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        listening = true;
        dictateButton.textContent = "⏹";
        dictateButton.setAttribute("aria-label", "Parar ditado");
        dictateButton.title = "Parar ditado";
        setStatus(
          useLocal
            ? "Ouvindo no dispositivo (pacote local). Diga o lançamento e aguarde a transcrição."
            : "Ouvindo. Diga o lançamento e aguarde a transcrição pelo reconhecimento de voz do navegador."
        );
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
        setStatus("Transcrição inserida. Revise o texto e gere a prévia.");
      };
      recognition.onerror = (event) => {
        if (event.error === "not-allowed" || event.error === "service-not-allowed") {
          setStatus(
            "O navegador não permitiu o microfone. Permita o acesso nas configurações do site " +
            "(cadeado na barra de endereços) e toque no botão do microfone de novo."
          );
        } else if (event.error === "audio-capture") {
          setStatus("Não consegui acessar o microfone (ausente ou em uso por outro programa).");
        } else if (event.error === "language-not-supported") {
          setStatus("Este navegador não suporta ditado em português. Abra o sistema no Chrome ou Edge atualizados.");
        } else if (event.error === "network") {
          setStatus("O reconhecimento de voz do navegador não respondeu (pode exigir internet). Você pode escrever a frase no campo.");
        } else if (event.error === "no-speech") {
          setStatus("Não ouvi nada. Toque no botão do microfone e fale o lançamento.");
        } else if (event.error !== "aborted") {
          setStatus("Não consegui transcrever. Você pode escrever a frase no campo e gerar a prévia.");
        }
      };
      recognition.onend = () => {
        listening = false;
        resetDictateButton();
        stopMediaTracks();
      };
      recognition.start();
    } catch (_) {
      listening = false;
      resetDictateButton();
      stopMediaTracks();
      setStatus("Não foi possível iniciar o ditado neste navegador/dispositivo. Você pode escrever a frase no campo.");
    }
  });

  // Se a permissão já foi concedida/negada antes, só informa — nunca pede sem clique.
  if (navigator.permissions && typeof navigator.permissions.query === "function") {
    try {
      navigator.permissions
        .query({ name: "microphone" })
        .then((permission) => {
          if (permission.state === "granted") {
            setStatus("Microfone já liberado neste dispositivo. Toque no botão do microfone quando quiser lançar.");
          } else if (permission.state === "denied") {
            setStatus(
              "O microfone está bloqueado para este site neste dispositivo. Permita nas " +
              "configurações do site e toque no botão do microfone de novo."
            );
          }
        })
        .catch(() => {});
    } catch (_) {
      // Navegadores sem a API de permissões seguem com o pedido no clique.
    }
  }

  checkLocalPack();
})();
