"""
FERRAMENTA: MOVIMENTAR MÍDIAS (FACILITADORES) - VERSÃO ULTRA VELOCIDADE 4.3
LÓGICA:
1. VÍDEOS: Move subpastas -> RAIZ de forma instantânea via os.rename()
   (apenas no modo completo).
2. IMAGENS: Move para RAIZ/00_IMAGENS/[SUBPASTA PRINCIPAL], preservando
   somente o nome da primeira subpasta abaixo da raiz.
3. MODOS DE OPERAÇÃO:
   - "completo": Move vídeos para a raiz e imagens para 00_IMAGENS/[nicho].
   - "imagens_apenas": Move apenas imagens; mantém os vídeos intocados.
4. CONTROLE DE FLUXO: Botões para Iniciar, Pausar/Retomar e Parar.
5. MONITORAMENTO: Logs, progresso, tempo decorrido e estimativa de tempo restante.
6. RELATÓRIO: Duração total incluída no resumo final.
"""

import os
import shutil
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk


class MovimentarVideosFrame(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)

        self.allowed_video_ext = [
            ".mp4", ".mkv", ".avi", ".mov", ".wmv",
            ".flv", ".webm", ".mpeg", ".mpg"
        ]
        self.allowed_image_ext = [
            ".jpg", ".jpeg", ".png", ".gif", ".bmp",
            ".webp", ".tiff", ".heic"
        ]

        self.is_running = False
        self.pausado = False
        self.stop_requested = False
        self.start_time = 0
        self.root_dir = None
        self.modo_execucao = "completo"

        # Variáveis da interface
        self.ui_progresso = 0.0
        self.ui_files_text = "Arquivos: 0/0"
        self.ui_timer_text = "Tempo: 00:00 | Restante: ~00:00"
        self.ui_errors_text = "Erros: 0"
        self.log_queue = []

        self.setup_ui()

    def setup_ui(self):
        self.configure(fg_color="transparent")

        ctk.CTkLabel(
            self,
            text="MOVIMENTAR VÍDEOS & IMAGENS",
            font=("Segoe UI", 20, "bold")
        ).pack(pady=(10, 20))

        # Seleção da pasta raiz
        frame_path = ctk.CTkFrame(
            self,
            fg_color="#1a1a1a",
            corner_radius=10
        )
        frame_path.pack(fill="x", padx=20, pady=10)

        self.btn_folder = ctk.CTkButton(
            frame_path,
            text="📁 SELECIONAR PASTA RAIZ",
            command=self.select_folder,
            fg_color="#3d3d3d"
        )
        self.btn_folder.grid(row=0, column=0, padx=15, pady=15)

        self.lbl_folder = ctk.CTkLabel(
            frame_path,
            text="Nenhum diretório selecionado",
            text_color="gray"
        )
        self.lbl_folder.grid(row=0, column=1, sticky="w")

        # Terminal de logs
        self.terminal = ctk.CTkTextbox(
            self,
            height=300,
            font=("Courier New", 12),
            fg_color="#000000",
            text_color="#2ecc71"
        )
        self.terminal.pack(fill="both", padx=20, pady=10)

        # Painel de status
        self.status_container = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self.status_container.pack(fill="x", padx=20)
        self.status_container.grid_columnconfigure((0, 1, 2), weight=1)

        self.lbl_files = ctk.CTkLabel(
            self.status_container,
            text="Arquivos: 0/0",
            font=("Segoe UI", 11, "bold")
        )
        self.lbl_files.grid(row=0, column=0, sticky="w")

        self.lbl_timer = ctk.CTkLabel(
            self.status_container,
            text="Tempo: 00:00 | Restante: ~00:00",
            font=("Segoe UI", 11)
        )
        self.lbl_timer.grid(row=0, column=1)

        self.lbl_errors = ctk.CTkLabel(
            self.status_container,
            text="Erros: 0",
            text_color="#e74c3c",
            font=("Segoe UI", 11, "bold")
        )
        self.lbl_errors.grid(row=0, column=2, sticky="e")

        # Barra de progresso
        self.progress_bar = ctk.CTkProgressBar(
            self,
            width=800,
            progress_color="#3498db"
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=(5, 20), padx=20)

        # Controles
        self.ctrl_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self.ctrl_frame.pack(pady=10)

        self.btn_start = ctk.CTkButton(
            self.ctrl_frame,
            text="▶ MOVER VÍDEOS & IMAGENS",
            fg_color="#2ecc71",
            hover_color="#27ae60",
            width=210,
            height=45,
            font=("Segoe UI", 11, "bold"),
            command=lambda: self.iniciar("completo")
        )
        self.btn_start.grid(row=0, column=0, padx=4)

        self.btn_start_images = ctk.CTkButton(
            self.ctrl_frame,
            text="🖼️ SEPARAR APENAS IMAGENS",
            fg_color="#9b59b6",
            hover_color="#8e44ad",
            width=210,
            height=45,
            font=("Segoe UI", 11, "bold"),
            command=lambda: self.iniciar("imagens_apenas")
        )
        self.btn_start_images.grid(row=0, column=1, padx=4)

        self.btn_pause = ctk.CTkButton(
            self.ctrl_frame,
            text="PAUSAR",
            state="disabled",
            width=110,
            height=45,
            command=self.alternar_pausa
        )
        self.btn_pause.grid(row=0, column=2, padx=4)

        self.btn_stop = ctk.CTkButton(
            self.ctrl_frame,
            text="PARAR",
            fg_color="#e74c3c",
            width=110,
            height=45,
            state="disabled",
            command=self.stop
        )
        self.btn_stop.grid(row=0, column=3, padx=4)

    def log(self, msg):
        timestamp = time.strftime("%H:%M:%S")
        self.log_queue.append(f"[{timestamp}] {msg}")

    def atualizar_interface_periodico(self):
        """Atualiza logs e progresso na thread principal."""
        if self.is_running:
            if self.log_queue:
                lote = self.log_queue[:]
                self.log_queue = self.log_queue[len(lote):]

                self.terminal.insert("end", "\n".join(lote) + "\n")

                linhas_total = float(
                    self.terminal.index("end-1c").split(".")[0]
                )
                if linhas_total > 1000:
                    self.terminal.delete(
                        "1.0",
                        f"{int(linhas_total - 1000)}.0"
                    )

                self.terminal.see("end")

            self.progress_bar.set(self.ui_progresso)
            self.lbl_files.configure(text=self.ui_files_text)
            self.lbl_errors.configure(text=self.ui_errors_text)
            self.lbl_timer.configure(text=self.ui_timer_text)

            self.after(100, self.atualizar_interface_periodico)

    def select_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.root_dir = Path(path)
            self.lbl_folder.configure(
                text=str(self.root_dir),
                text_color="white"
            )

    def alternar_pausa(self):
        self.pausado = not self.pausado
        self.btn_pause.configure(
            text="RETOMAR" if self.pausado else "PAUSAR"
        )

        if self.pausado:
            self.log("Processo pausado pelo usuário.")
        else:
            self.log("Processo retomado.")

    def stop(self):
        self.stop_requested = True
        self.log("Solicitando parada segura...")

    def iniciar(self, modo):
        if not self.root_dir or not self.root_dir.exists():
            messagebox.showwarning(
                "Aviso",
                "Selecione uma pasta válida."
            )
            return

        self.modo_execucao = modo
        self.is_running = True
        self.pausado = False
        self.stop_requested = False
        self.start_time = time.time()

        self.btn_start.configure(state="disabled")
        self.btn_start_images.configure(state="disabled")
        self.btn_folder.configure(state="disabled")
        self.btn_pause.configure(state="normal", text="PAUSAR")
        self.btn_stop.configure(state="normal")

        self.terminal.delete("1.0", "end")

        if hasattr(self.master.master, "btn_menu"):
            self.master.master.btn_menu.configure(state="disabled")

        self.log_queue = []
        self.atualizar_interface_periodico()

        threading.Thread(
            target=self.worker,
            daemon=True
        ).start()

    def worker(self):
        try:
            self.log(
                f"Iniciando varredura rápida no modo: "
                f"{self.modo_execucao.upper()}..."
            )

            img_dir = self.root_dir / "00_IMAGENS"
            img_dir.mkdir(exist_ok=True)

            root_dir_str = str(self.root_dir)
            todos_arquivos = []

            # Evita reexaminar as pastas de destino e conferência.
            for root, dirs, files in os.walk(root_dir_str):
                if self.stop_requested:
                    break

                dirs[:] = [
                    d for d in dirs
                    if d not in ("00_IMAGENS", "00_CONFERENCIA")
                ]

                for file in files:
                    if file.startswith(".") or file.startswith("._"):
                        continue

                    ext = os.path.splitext(file)[1].lower()

                    if self.modo_execucao == "imagens_apenas":
                        if ext in self.allowed_image_ext:
                            todos_arquivos.append(
                                (os.path.join(root, file), file, ext)
                            )
                    elif (
                        ext in self.allowed_video_ext
                        or ext in self.allowed_image_ext
                    ):
                        todos_arquivos.append(
                            (os.path.join(root, file), file, ext)
                        )

            total = len(todos_arquivos)

            if total == 0:
                self.log("Nenhum arquivo qualificado encontrado para este modo.")
                return

            self.log(
                f"Varredura concluída! {total} arquivos prontos "
                "para movimentação."
            )

            movidos_v = 0
            movidos_i = 0
            erros = 0

            for i, (arq_path, name, ext) in enumerate(
                todos_arquivos,
                1
            ):
                while self.pausado and not self.stop_requested:
                    time.sleep(0.1)

                if self.stop_requested:
                    break

                try:
                    if ext in self.allowed_video_ext:
                        # Destino dos vídeos mantido sem alterações.
                        dest_path = os.path.join(root_dir_str, name)
                        tipo = "VÍDEO"
                    else:
                        # Imagens dentro de uma subpasta são direcionadas
                        # para 00_IMAGENS/[nome da primeira subpasta].
                        caminho_relativo = Path(arq_path).relative_to(
                            self.root_dir
                        )

                        if len(caminho_relativo.parts) > 1:
                            nome_subpasta_principal = (
                                caminho_relativo.parts[0]
                            )
                            pasta_destino = (
                                img_dir / nome_subpasta_principal
                            )
                            pasta_destino.mkdir(
                                parents=True,
                                exist_ok=True
                            )
                        else:
                            # Imagens diretamente na raiz vão para
                            # 00_IMAGENS, sem subpasta adicional.
                            pasta_destino = img_dir

                        dest_path = str(pasta_destino / name)
                        tipo = "IMAGEM"

                    if arq_path != dest_path:
                        if os.path.exists(dest_path):
                            nome_sem_ext, _ = os.path.splitext(name)
                            novo_nome = (
                                f"{nome_sem_ext}_{int(time.time())}{ext}"
                            )
                            dest_path = os.path.join(
                                os.path.dirname(dest_path),
                                novo_nome
                            )

                        try:
                            os.rename(arq_path, dest_path)
                        except OSError:
                            shutil.move(arq_path, dest_path)

                        if tipo == "VÍDEO":
                            movidos_v += 1
                        else:
                            movidos_i += 1

                        self.log(
                            f"MOVIDO: {name} -> "
                            f"{os.path.relpath(dest_path, root_dir_str)}"
                        )

                except Exception as e:
                    erros += 1
                    self.log(f"ERRO: {name} | {e}")

                elapsed = time.time() - self.start_time
                avg = elapsed / i if i > 0 else 0
                eta = avg * (total - i)

                self.ui_progresso = i / total
                self.ui_files_text = f"Arquivos: {i}/{total}"
                self.ui_errors_text = f"Erros: {erros}"
                self.ui_timer_text = (
                    f"Tempo: {time.strftime('%M:%S', time.gmtime(elapsed))} "
                    f"| Restante: ~"
                    f"{time.strftime('%M:%S', time.gmtime(eta))}"
                )

            if not self.stop_requested:
                self.log("Limpando pastas vazias...")
                self.remover_pastas_vazias(root_dir_str)

            duracao_total = time.strftime(
                "%H:%M:%S",
                time.gmtime(time.time() - self.start_time)
            )

            self.log("\n" + "=" * 40)
            self.log("RELATÓRIO FINAL")
            self.log(f"Modo Executado: {self.modo_execucao.upper()}")
            self.log(f"Duração Total: {duracao_total}")
            self.log(f"Vídeos na Raiz: {movidos_v}")
            self.log(f"Imagens em 00_IMAGENS: {movidos_i}")
            self.log(f"Erros: {erros}")
            self.log("=" * 40)

        except Exception as e:
            self.log(f"ERRO CRÍTICO NO PROCESSO: {e}")
        finally:
            self.finalizar()

    def remover_pastas_vazias(self, path):
        for root, dirs, files in os.walk(path, topdown=False):
            for name in dirs:
                dir_path = os.path.join(root, name)

                if name in ("00_IMAGENS", "00_CONFERENCIA"):
                    continue

                try:
                    if not os.listdir(dir_path):
                        os.rmdir(dir_path)
                except OSError:
                    pass

    def finalizar(self):
        self.after(0, self.finalizar_main_thread)

    def finalizar_main_thread(self):
        self.is_running = False

        if self.log_queue:
            self.terminal.insert(
                "end",
                "\n".join(self.log_queue) + "\n"
            )
            self.log_queue = []
            self.terminal.see("end")

        self.progress_bar.set(self.ui_progresso)
        self.lbl_files.configure(text=self.ui_files_text)
        self.lbl_errors.configure(text=self.ui_errors_text)
        self.lbl_timer.configure(text=self.ui_timer_text)

        self.btn_start.configure(state="normal")
        self.btn_start_images.configure(state="normal")
        self.btn_folder.configure(state="normal")
        self.btn_pause.configure(state="disabled", text="PAUSAR")
        self.btn_stop.configure(state="disabled")

        if hasattr(self.master.master, "btn_menu"):
            self.master.master.btn_menu.configure(state="normal")

        messagebox.showinfo("Fim", "Processo concluído.")