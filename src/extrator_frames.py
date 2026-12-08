"""
FERRAMENTA: EXTRATOR DE FRAMES E TRECHOS (FACILITADORES) - VERSÃO 1.2
LÓGICA:
1. VARREDURA: Percorre recursivamente a pasta escolhida e localiza todos os vídeos.
2. MODO FRAME: Captura o frame no tempo informado (em segundos) e salva em JPG
   dentro de uma pasta "frames" ao lado do vídeo.
3. MODO TRECHO: Extrai um trecho do início do vídeo com a duração informada (em segundos)
   e salva em uma pasta "trechos" ao lado do vídeo, sem recodificar (ffmpeg -c copy).
4. ESTRUTURA MASSIVA: Ignora pastas "frames", "trechos" e pastas ocultas durante a varredura.
5. TRAVAS DE SEGURANÇA MÁXIMA (NO-ESCAPE):
   - Bloqueia o fechamento da janela (Alt+F4 / Botão X) enquanto o processo estiver rodando.
   - Desabilita recursivamente todos os botões e menus de navegação externos ao frame.
6. INTERFACE THREAD-SAFE: Atualização de progresso e logs via polling a cada 100ms para evitar travamentos.
"""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import cv2


class ExtratorFramesFrame(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.allowed_video_ext = [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".mpeg", ".mpg"]
        self.nome_pasta_frames = "frames"
        self.nome_pasta_trechos = "trechos"
        self.modo = "FRAME"
        self.modo_execucao = "FRAME"
        self.valor_tempo = 1.0
        self.is_running = False
        self.pausado = False
        self.stop_requested = False
        self.start_time = 0
        self.root_dir = None
        self.root_window = None
        self.original_close_handler = None

        # Variáveis de controle de UI (Thread-Safe)
        self.ui_progresso = 0.0
        self.ui_stats_text = "Vídeos Processados: 0/0 | Tempo: 00:00 | Restante: ~00:00"
        self.ui_status_text = "Status: Aguardando Comando"
        self.log_queue = []

        self.setup_ui()

    def setup_ui(self):
        self.configure(fg_color="transparent")

        # Título
        ctk.CTkLabel(self, text="EXTRATOR DE FRAMES E TRECHOS",
                     font=("Segoe UI", 20, "bold")).pack(pady=(10, 15))

        # Painel de Configurações
        config_frame = ctk.CTkFrame(self, fg_color="#1a1a1a", corner_radius=10)
        config_frame.pack(fill="x", padx=20, pady=10)
        config_frame.grid_columnconfigure(1, weight=1)

        # Pasta de Origem
        ctk.CTkLabel(config_frame, text="Pasta de Vídeos:", font=("Segoe UI", 12, "bold")).grid(row=0, column=0, padx=15, pady=(15, 8), sticky="w")
        origin_subframe = ctk.CTkFrame(config_frame, fg_color="transparent")
        origin_subframe.grid(row=0, column=1, padx=15, pady=(15, 8), sticky="ew")

        self.btn_origin = ctk.CTkButton(origin_subframe, text="📁 SELECIONAR PASTA",
                                        command=self.select_origin_folder, fg_color="#3d3d3d", width=160)
        self.btn_origin.pack(side="left")

        self.lbl_origin = ctk.CTkLabel(origin_subframe, text="Selecione a pasta com os vídeos (inclui subpastas)", text_color="gray")
        self.lbl_origin.pack(side="left", padx=10)

        # Modo de Extração (NOVO)
        ctk.CTkLabel(config_frame, text="Modo de Extração:", font=("Segoe UI", 12, "bold")).grid(row=1, column=0, padx=15, pady=(0, 8), sticky="w")
        self.seg_modo = ctk.CTkSegmentedButton(config_frame, values=["FRAME", "TRECHO"],
                                               command=self.alterar_modo)
        self.seg_modo.set("FRAME")
        self.seg_modo.grid(row=1, column=1, padx=15, pady=(0, 8), sticky="w")

        # Tempo / Duração
        self.lbl_tempo = ctk.CTkLabel(config_frame, text="Tempo do Frame (s):", font=("Segoe UI", 12, "bold"))
        self.lbl_tempo.grid(row=2, column=0, padx=15, pady=(0, 15), sticky="w")
        tempo_subframe = ctk.CTkFrame(config_frame, fg_color="transparent")
        tempo_subframe.grid(row=2, column=1, padx=15, pady=(0, 15), sticky="w")

        self.entry_tempo = ctk.CTkEntry(tempo_subframe, width=120, placeholder_text="Ex: 1.5")
        self.entry_tempo.insert(0, "1.0")
        self.entry_tempo.pack(side="left")

        self.lbl_tempo_desc = ctk.CTkLabel(tempo_subframe, text="segundos (ex: 1.5 = 1 segundo e meio)", text_color="gray")
        self.lbl_tempo_desc.pack(side="left", padx=10)

        # Terminal de Logs
        self.terminal = ctk.CTkTextbox(self, height=250, font=("Courier New", 12),
                                       fg_color="#000000", text_color="#3498db")
        self.terminal.pack(fill="both", expand=True, padx=20, pady=10)

        # Barra de Status e Progresso
        self.status_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.status_frame.pack(fill="x", padx=20)

        self.progress_bar = ctk.CTkProgressBar(self.status_frame, width=800, progress_color="#3498db")
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=5)

        self.lbl_stats = ctk.CTkLabel(self.status_frame, text="Vídeos Processados: 0/0 | Tempo: 00:00 | Restante: ~00:00",
                                      font=("Segoe UI", 11, "bold"))
        self.lbl_stats.pack(pady=2)

        self.lbl_status = ctk.CTkLabel(self, text="Status: Aguardando Comando", font=("Segoe UI", 12))
        self.lbl_status.pack(pady=(0, 10))

        # Controles
        self.ctrl_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.ctrl_frame.pack(pady=10)

        self.btn_start = ctk.CTkButton(self.ctrl_frame, text="▶ INICIAR EXTRAÇÃO", fg_color="#3498db",
                                       hover_color="#2980b9", width=220, height=45,
                                       font=("Segoe UI", 13, "bold"), command=self.iniciar)
        self.btn_start.grid(row=0, column=0, padx=10)

        self.btn_pause = ctk.CTkButton(self.ctrl_frame, text="PAUSAR", state="disabled",
                                       width=120, height=45, command=self.alternar_pausa)
        self.btn_pause.grid(row=0, column=1, padx=5)

        self.btn_stop = ctk.CTkButton(self.ctrl_frame, text="PARAR", fg_color="#e74c3c",
                                      width=120, height=45, state="disabled", command=self.stop)
        self.btn_stop.grid(row=0, column=2, padx=5)

    def log(self, msg):
        timestamp = time.strftime('%H:%M:%S')
        self.log_queue.append(f"[{timestamp}] {msg}")

    def atualizar_interface_periodico(self):
        """Atualiza a interface gráfica de forma segura a partir da Main Thread."""
        if self.is_running:
            if self.log_queue:
                lote = self.log_queue[:]
                self.log_queue = self.log_queue[len(lote):]
                self.terminal.insert("end", "\n".join(lote) + "\n")

                # Limita tamanho do terminal para evitar lentidão
                linhas_total = float(self.terminal.index('end-1c').split('.')[0])
                if linhas_total > 1000:
                    self.terminal.delete("1.0", f"{int(linhas_total - 1000)}.0")
                self.terminal.see("end")

            self.progress_bar.set(self.ui_progresso)
            self.lbl_stats.configure(text=self.ui_stats_text)
            self.lbl_status.configure(text=self.ui_status_text)
            self.after(100, self.atualizar_interface_periodico)

    def select_origin_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.root_dir = Path(path)
            self.lbl_origin.configure(text=str(self.root_dir), text_color="white")

    def alterar_modo(self, valor):
        """Troca os textos do campo de tempo conforme o modo escolhido."""
        self.modo = valor
        if valor == "TRECHO":
            self.lbl_tempo.configure(text="Duração do Trecho (s):")
            self.lbl_tempo_desc.configure(text="segundos extraídos a partir do início do vídeo (ex: 10)")
        else:
            self.lbl_tempo.configure(text="Tempo do Frame (s):")
            self.lbl_tempo_desc.configure(text="segundos (ex: 1.5 = 1 segundo e meio)")

    def alternar_pausa(self):
        self.pausado = not self.pausado
        self.btn_pause.configure(text="RETOMAR" if self.pausado else "PAUSAR")
        if self.pausado:
            self.log("Processo pausado pelo usuário.")
        else:
            self.log("Processo retomado.")

    def stop(self):
        self.stop_requested = True
        self.log("Solicitando parada imediata...")

    def bloquear_fechamento(self):
        """Callback acionado se o usuário tentar fechar a janela principal do Windows."""
        messagebox.showerror(
            "OPERAÇÃO BLOQUEADA",
            "A extração está em andamento! O programa não pode ser fechado até que o processo seja concluído ou parado definitivamente."
        )

    def alternar_botoes_externos(self, state):
        """Desabilita recursivamente todos os botões e entradas de texto fora deste frame."""
        root = self.winfo_toplevel()
        self._set_state_recursive(root, state)

    def _set_state_recursive(self, widget, state):
        for child in widget.winfo_children():
            if child == self or self.is_ancestor_of(child):
                continue
            if isinstance(child, (ctk.CTkButton, ctk.CTkEntry)):
                try:
                    child.configure(state=state)
                except:
                    pass
            self._set_state_recursive(child, state)

    def is_ancestor_of(self, widget):
        parent = widget.master
        while parent:
            if parent == self:
                return True
            parent = parent.master
        return False

    def iniciar(self):
        if not self.root_dir or not self.root_dir.exists():
            messagebox.showwarning("Aviso", "Selecione uma pasta de vídeos válida.")
            return

        try:
            valor = float(self.entry_tempo.get().strip().replace(",", "."))
            if valor < 0 or (self.seg_modo.get() == "TRECHO" and valor == 0):
                raise ValueError("Valor inválido")
        except ValueError:
            if self.seg_modo.get() == "TRECHO":
                messagebox.showwarning("Aviso", "Informe a duração do trecho em segundos (maior que zero).")
            else:
                messagebox.showwarning("Aviso", "Informe um tempo válido em segundos (ex: 1.5).")
            return

        if self.seg_modo.get() == "TRECHO" and not shutil.which("ffmpeg"):
            messagebox.showerror("Erro", "O modo TRECHO precisa do ffmpeg instalado e disponível no PATH do sistema.")
            return

        self.modo_execucao = self.seg_modo.get()
        self.valor_tempo = valor
        self.is_running = True
        self.pausado = False
        self.stop_requested = False

        # ATIVA TRAVAS DE SEGURANÇA DE INTERFACE (NO-ESCAPE)
        self.root_window = self.winfo_toplevel()
        self.original_close_handler = self.root_window.protocol("WM_DELETE_WINDOW")
        self.root_window.protocol("WM_DELETE_WINDOW", self.bloquear_fechamento)

        self.alternar_botoes_externos("disabled")

        # Bloqueia controles internos
        self.btn_start.configure(state="disabled")
        self.btn_origin.configure(state="disabled")
        self.seg_modo.configure(state="disabled")
        self.entry_tempo.configure(state="disabled")
        self.btn_pause.configure(state="normal", text="PAUSAR")
        self.btn_stop.configure(state="normal")

        self.terminal.delete("1.0", "end")
        self.log_queue = []
        self.atualizar_interface_periodico()
        threading.Thread(target=self.worker, daemon=True).start()

    def _remover_arquivo_parcial(self, arquivo):
        if arquivo.exists():
            try:
                os.remove(arquivo)
            except:
                pass

    def extrair_frame(self, video_path, dst_file):
        """Captura o frame no tempo escolhido e salva como JPG."""
        cap = cv2.VideoCapture(str(video_path))
        try:
            if not cap.isOpened():
                raise RuntimeError("não foi possível abrir o vídeo.")

            if self.stop_requested:
                raise InterruptedError("Operação interrompida pelo usuário.")
            while self.pausado and not self.stop_requested:
                time.sleep(0.1)

            cap.set(cv2.CAP_PROP_POS_MSEC, self.valor_tempo * 1000)
            ok, frame = cap.read()

            # Se o tempo for maior que a duração do vídeo, usa o último frame disponível
            if not ok:
                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                if total_frames > 0:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, total_frames - 1)
                    ok, frame = cap.read()
                    if ok:
                        self.log(f"    Tempo maior que a duração; usado o último frame de {video_path.name}")

            if not ok or frame is None:
                raise RuntimeError("não foi possível ler o frame no tempo informado.")

            if self.stop_requested:
                raise InterruptedError("Operação interrompida pelo usuário.")

            ok_enc, buffer = cv2.imencode(".jpg", frame)
            if not ok_enc:
                raise RuntimeError("falha ao codificar a imagem.")

            dst_file.parent.mkdir(parents=True, exist_ok=True)
            with open(dst_file, "wb") as f:
                f.write(buffer.tobytes())
        finally:
            cap.release()

    def extrair_trecho(self, video_path, dst_file):
        """Extrai os primeiros N segundos do vídeo sem recodificar (ffmpeg -c copy)."""
        if self.stop_requested:
            raise InterruptedError("Operação interrompida pelo usuário.")
        while self.pausado and not self.stop_requested:
            time.sleep(0.1)

        dst_file.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-t", f"{self.valor_tempo:.3f}", "-i", str(video_path),
            "-c", "copy", "-avoid_negative_ts", "make_zero",
            str(dst_file)
        ]

        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **kwargs)

        while proc.poll() is None:
            if self.stop_requested:
                proc.kill()
                proc.wait()
                self._remover_arquivo_parcial(dst_file)
                raise InterruptedError("Operação interrompida pelo usuário.")
            time.sleep(0.1)

        _, erro = proc.communicate()
        if proc.returncode != 0:
            self._remover_arquivo_parcial(dst_file)
            linhas = erro.decode("utf-8", errors="ignore").strip().splitlines()
            raise RuntimeError(linhas[-1] if linhas else "falha ao executar o ffmpeg.")

    def worker(self):
        try:
            self.log("Iniciando varredura de vídeos...")
            self.start_time = time.time()

            pastas_ignoradas = {self.nome_pasta_frames.lower(), self.nome_pasta_trechos.lower()}

            videos = []
            for root, dirs, files in os.walk(str(self.root_dir)):
                if self.stop_requested:
                    break

                # Poda a varredura: ignora pastas ocultas e pastas de saída já criadas
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d.lower() not in pastas_ignoradas]

                for file in files:
                    if not file.startswith(".") and not file.startswith("._"):
                        ext = os.path.splitext(file)[1].lower()
                        if ext in self.allowed_video_ext:
                            videos.append(Path(root) / file)

            if self.stop_requested:
                self.log("Operação cancelada durante a varredura.")
                return

            total = len(videos)
            self.log(f"Varredura concluída! Encontrados {total} vídeos.")

            if total == 0:
                self.log("Nenhum vídeo encontrado na pasta selecionada.")
                return

            if self.modo_execucao == "TRECHO":
                self.log(f"Modo TRECHO: duração de {self.valor_tempo:.2f} s a partir do início.")
            else:
                self.log(f"Modo FRAME: tempo do frame {self.valor_tempo:.2f} s.")

            salvos = 0
            erros = 0

            for idx, video_path in enumerate(videos, 1):
                if self.stop_requested:
                    break

                while self.pausado and not self.stop_requested:
                    time.sleep(0.1)

                try:
                    if self.modo_execucao == "TRECHO":
                        # Pasta "trechos" criada dentro da mesma pasta onde está o vídeo
                        dst_file = video_path.parent / self.nome_pasta_trechos / video_path.name
                        self.log(f"  -> Extraindo trecho ({idx}/{total}): {video_path.name}")
                        self.ui_status_text = f"Extraindo trecho: {video_path.name}"
                        self.extrair_trecho(video_path, dst_file)
                    else:
                        # Pasta "frames" criada dentro da mesma pasta onde está o vídeo
                        dst_file = video_path.parent / self.nome_pasta_frames / f"{video_path.stem}.jpg"
                        self.log(f"  -> Extraindo frame ({idx}/{total}): {video_path.name}")
                        self.ui_status_text = f"Extraindo: {video_path.name}"
                        self.extrair_frame(video_path, dst_file)

                    salvos += 1
                except InterruptedError as ie:
                    self.log(f"Processo interrompido: {ie}")
                    break
                except Exception as e:
                    erros += 1
                    self.log(f"ERRO em {video_path.name}: {e}")

                # Atualiza métricas e progresso
                self.ui_progresso = idx / total
                elapsed = time.time() - self.start_time
                tempo_decorrido = time.strftime("%M:%S", time.gmtime(elapsed))
                velocidade = idx / elapsed if elapsed > 0 else 0
                restante = (total - idx) / velocidade if velocidade > 0 else 0
                tempo_restante = time.strftime("%M:%S", time.gmtime(restante))
                self.ui_stats_text = f"Vídeos Processados: {idx}/{total} | Salvos: {salvos} | Erros: {erros} | Tempo: {tempo_decorrido} | Restante: ~{tempo_restante}"

            # Resumo Final
            duracao = time.strftime('%H:%M:%S', time.gmtime(time.time() - self.start_time))
            self.log("\n" + "=" * 40)
            self.log("RESUMO FINAL DA OPERAÇÃO")
            self.log(f"Modo: {self.modo_execucao}")
            self.log(f"Duração Total: {duracao}")
            self.log(f"Salvos com Sucesso: {salvos}")
            self.log(f"Falhas/Erros: {erros}")
            if self.modo_execucao == "TRECHO":
                self.log("Trechos salvos nas pastas 'trechos' dentro de cada pasta de vídeo.")
            else:
                self.log("Frames salvos nas pastas 'frames' dentro de cada pasta de vídeo.")
            self.log("=" * 40)

        except Exception as e:
            self.log(f"ERRO CRÍTICO NO PROCESSO: {e}")
        finally:
            self.finalizar()

    def finalizar(self):
        self.after(0, self.finalizar_main_thread)

    def finalizar_main_thread(self):
        self.is_running = False

        # Despeja logs finais restantes
        if self.log_queue:
            self.terminal.insert("end", "\n".join(self.log_queue) + "\n")
            self.log_queue = []
            self.terminal.see("end")

        self.progress_bar.set(self.ui_progresso)
        self.lbl_stats.configure(text=self.ui_stats_text)
        self.lbl_status.configure(text="Concluído." if not self.stop_requested else "Interrompido.")

        # DESATIVA TODAS AS TRAVAS DE SEGURANÇA E RESTAURA COMPORTAMENTO PADRÃO
        if self.root_window:
            if self.original_close_handler:
                self.root_window.protocol("WM_DELETE_WINDOW", self.original_close_handler)
            else:
                self.root_window.protocol("WM_DELETE_WINDOW", self.root_window.destroy)

        self.alternar_botoes_externos("normal")

        # Libera controles internos
        self.btn_start.configure(state="normal")
        self.btn_origin.configure(state="normal")
        self.seg_modo.configure(state="normal")
        self.entry_tempo.configure(state="normal")
        self.btn_pause.configure(state="disabled")
        self.btn_stop.configure(state="disabled")

        messagebox.showinfo("Fim", "Processo de extração finalizado.")