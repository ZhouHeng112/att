#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
视频转录 GUI 应用
功能：
1. 选择视频/音频文件
2. 转换为标准音频格式
3. 进行语音转录
4. 显示转录结果
"""

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
from pathlib import Path

# 导入我们的功能模块
from mediatoaudio import ensure_wav_16k_mono
from att import transcribe


class TranscriptionGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("视频语音转录工具")
        self.root.geometry("800x700")
        
        # 选中的文件路径
        self.selected_file = None
        self.audio_file = None
        
        # 创建界面
        self.create_widgets()
    
    def create_widgets(self):
        """创建所有界面组件"""
        
        # 标题
        title_label = tk.Label(
            self.root,
            text="视频语音转录工具",
            font=("Arial", 18, "bold"),
            pady=20
        )
        title_label.pack()
        
        # 文件选择区域
        file_frame = tk.Frame(self.root, padx=20, pady=10)
        file_frame.pack(fill=tk.X)
        
        tk.Label(file_frame, text="选择文件：", font=("Arial", 12)).pack(side=tk.LEFT)
        
        self.file_path_label = tk.Label(
            file_frame,
            text="未选择文件",
            fg="gray",
            font=("Arial", 10),
            anchor="w"
        )
        self.file_path_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 0))
        
        # 按钮区域
        button_frame = tk.Frame(self.root, padx=20, pady=10)
        button_frame.pack(fill=tk.X)
        
        # 选择文件按钮
        self.select_btn = tk.Button(
            button_frame,
            text="选择文件",
            command=self.select_file,
            bg="#4CAF50",
            fg="white",
            font=("Arial", 12),
            padx=20,
            pady=5,
            cursor="hand2"
        )
        self.select_btn.pack(side=tk.LEFT, padx=5)
        
        # 上传（确认）按钮
        self.upload_btn = tk.Button(
            button_frame,
            text="上传",
            command=self.upload_file,
            bg="#2196F3",
            fg="white",
            font=("Arial", 12),
            padx=20,
            pady=5,
            cursor="hand2",
            state=tk.DISABLED
        )
        self.upload_btn.pack(side=tk.LEFT, padx=5)
        
        # 转录按钮
        self.transcribe_btn = tk.Button(
            button_frame,
            text="开始转录",
            command=self.start_transcription,
            bg="#FF9800",
            fg="white",
            font=("Arial", 12),
            padx=20,
            pady=5,
            cursor="hand2",
            state=tk.DISABLED
        )
        self.transcribe_btn.pack(side=tk.LEFT, padx=5)
        
        # 状态标签
        self.status_label = tk.Label(
            self.root,
            text="状态：等待选择文件",
            font=("Arial", 10),
            fg="gray",
            pady=5
        )
        self.status_label.pack()
        
        # 进度条区域
        progress_frame = tk.Frame(self.root, padx=20, pady=10)
        progress_frame.pack(fill=tk.X)
        
        tk.Label(progress_frame, text="进度：", font=("Arial", 10)).pack(side=tk.LEFT)
        
        self.progress_var = tk.StringVar(value="")
        self.progress_label = tk.Label(
            progress_frame,
            textvariable=self.progress_var,
            font=("Arial", 10),
            fg="blue"
        )
        self.progress_label.pack(side=tk.LEFT, padx=(10, 0))
        
        # 结果显示区域
        result_frame = tk.Frame(self.root, padx=20, pady=10)
        result_frame.pack(fill=tk.BOTH, expand=True)
        
        tk.Label(
            result_frame,
            text="转录结果：",
            font=("Arial", 12, "bold")
        ).pack(anchor=tk.W)
        
        # 使用 ScrolledText 显示结果，支持滚动
        self.result_text = scrolledtext.ScrolledText(
            result_frame,
            wrap=tk.WORD,
            font=("Arial", 10),
            height=20,
            padx=10,
            pady=10
        )
        self.result_text.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        
        # 底部信息
        info_label = tk.Label(
            self.root,
            text="支持格式：视频 (mp4, mov, avi 等) 和音频 (mp3, wav, m4a 等)",
            font=("Arial", 9),
            fg="gray",
            pady=5
        )
        info_label.pack()
    
    def select_file(self):
        """选择文件"""
        file_path = filedialog.askopenfilename(
            title="选择视频或音频文件",
            filetypes=[
                ("所有支持的格式", "*.mp4 *.mov *.avi *.mkv *.flv *.mp3 *.wav *.m4a *.flac"),
                ("视频文件", "*.mp4 *.mov *.avi *.mkv *.flv"),
                ("音频文件", "*.mp3 *.wav *.m4a *.flac"),
                ("所有文件", "*.*")
            ]
        )
        
        if file_path:
            self.selected_file = file_path
            # 显示文件名（如果太长则截断）
            file_name = Path(file_path).name
            if len(file_name) > 50:
                file_name = "..." + file_name[-47:]
            self.file_path_label.config(text=file_name, fg="black")
            self.status_label.config(text=f"状态：已选择文件 - {Path(file_path).name}", fg="green")
            self.upload_btn.config(state=tk.NORMAL)
            self.result_text.delete(1.0, tk.END)  # 清空之前的结果
    
    def upload_file(self):
        """上传文件（实际上是将视频转换为音频）"""
        if not self.selected_file:
            messagebox.showwarning("警告", "请先选择文件！")
            return
        
        # 禁用按钮，显示进度
        self.upload_btn.config(state=tk.DISABLED)
        self.transcribe_btn.config(state=tk.DISABLED)
        self.status_label.config(text="状态：正在转换音频格式...", fg="blue")
        self.progress_var.set("正在处理，请稍候...")
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "正在转换视频/音频为标准格式...\n\n")
        
        # 在后台线程中执行转换（避免界面卡顿）
        def convert_audio():
            try:
                # 转换为标准 wav 格式
                self.audio_file = ensure_wav_16k_mono(
                    self.selected_file,
                    out_dir="./cache_audio",
                    overwrite=False
                )
                
                # 转换成功，在主线程更新界面
                self.root.after(0, self.upload_success)
            except Exception as e:
                # 转换失败，在主线程显示错误
                self.root.after(0, lambda: self.upload_error(str(e)))
        
        # 启动后台线程
        thread = threading.Thread(target=convert_audio, daemon=True)
        thread.start()
    
    def upload_success(self):
        """上传/转换成功"""
        self.status_label.config(text="状态：文件已就绪，可以开始转录", fg="green")
        self.progress_var.set("转换完成！")
        self.transcribe_btn.config(state=tk.NORMAL)
        self.upload_btn.config(state=tk.DISABLED)
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "✓ 音频转换完成！\n\n")
        self.result_text.insert(tk.END, f"音频文件：{self.audio_file}\n\n")
        self.result_text.insert(tk.END, "点击「开始转录」按钮开始语音识别...\n")
        messagebox.showinfo("成功", "文件已准备就绪，可以开始转录了！")
    
    def upload_error(self, error_msg):
        """上传/转换失败"""
        self.status_label.config(text="状态：转换失败", fg="red")
        self.progress_var.set("")
        self.upload_btn.config(state=tk.NORMAL)
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, f"✗ 转换失败：\n{error_msg}\n")
        messagebox.showerror("错误", f"文件转换失败：\n{error_msg}")
    
    def start_transcription(self):
        """开始转录"""
        if not self.audio_file:
            messagebox.showwarning("警告", "请先上传文件！")
            return
        
        # 禁用按钮
        self.transcribe_btn.config(state=tk.DISABLED)
        self.status_label.config(text="状态：正在转录中...", fg="blue")
        self.progress_var.set("正在识别语音，请耐心等待...")
        
        # 清空结果区域，显示开始信息
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "开始语音转录...\n\n")
        self.result_text.insert(tk.END, "提示：首次运行会下载 Whisper 模型，可能需要几分钟。\n\n")
        self.result_text.insert(tk.END, "转录中，请稍候...\n\n")
        self.result_text.see(tk.END)
        
        # 在后台线程中执行转录（避免界面卡顿）
        def do_transcription():
            try:
                # 执行转录
                result = transcribe(self.audio_file)
                
                # 转录成功，在主线程显示结果
                self.root.after(0, lambda: self.transcription_success(result))
            except Exception as e:
                # 转录失败，在主线程显示错误
                self.root.after(0, lambda: self.transcription_error(str(e)))
        
        # 启动后台线程
        thread = threading.Thread(target=do_transcription, daemon=True)
        thread.start()
    
    def transcription_success(self, result):
        """转录成功"""
        self.status_label.config(text="状态：转录完成", fg="green")
        self.progress_var.set("转录完成！")
        self.transcribe_btn.config(state=tk.NORMAL)
        
        # 显示结果
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "=" * 60 + "\n")
        self.result_text.insert(tk.END, "转录结果\n")
        self.result_text.insert(tk.END, "=" * 60 + "\n\n")
        
        self.result_text.insert(tk.END, f"检测到的语言：{result['detected_language']}\n\n")
        
        self.result_text.insert(tk.END, "-" * 60 + "\n")
        self.result_text.insert(tk.END, "完整文本：\n")
        self.result_text.insert(tk.END, "-" * 60 + "\n\n")
        self.result_text.insert(tk.END, result['full_text'] + "\n\n")
        
        self.result_text.insert(tk.END, "-" * 60 + "\n")
        self.result_text.insert(tk.END, "分段详情（带时间戳）：\n")
        self.result_text.insert(tk.END, "-" * 60 + "\n\n")
        
        # 显示分段信息
        for seg in result['segments']:
            self.result_text.insert(
                tk.END,
                f"[{seg['start']:.2f}s - {seg['end']:.2f}s] {seg['text']}\n"
            )
        
        self.result_text.see(tk.END)  # 滚动到底部
        
        messagebox.showinfo("成功", "转录完成！")
    
    def transcription_error(self, error_msg):
        """转录失败"""
        self.status_label.config(text="状态：转录失败", fg="red")
        self.progress_var.set("")
        self.transcribe_btn.config(state=tk.NORMAL)
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, f"✗ 转录失败：\n{error_msg}\n")
        messagebox.showerror("错误", f"转录失败：\n{error_msg}")


def main():
    """主函数"""
    root = tk.Tk()
    app = TranscriptionGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()



