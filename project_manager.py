import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime
from functools import cmp_to_key
from pathlib import Path
from tkinter import (
    BOTH,
    END,
    LEFT,
    RIGHT,
    TOP,
    X,
    Y,
    Button,
    Entry,
    Frame,
    Label,
    LabelFrame,
    Listbox,
    Menu,
    StringVar,
    Tk,
    Toplevel,
    filedialog,
    messagebox,
)
from tkinter import ttk


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "project_manager.db"
VERSION_DIR_NAME = ".pm_versions"

FILE_EXTENSIONS = {
    ".dwg": "CAD",
    ".dwf": "CAD",
    ".dsd": "CAD图纸集",
    ".pdf": "PDF",
    ".doc": "Word",
    ".docx": "Word",
    ".xls": "Excel",
    ".xlsx": "Excel",
}


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                root_path TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                path TEXT NOT NULL,
                relative_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                extension TEXT NOT NULL,
                file_type TEXT NOT NULL,
                stage TEXT,
                discipline TEXT,
                version TEXT,
                owner TEXT,
                remark TEXT,
                size_bytes INTEGER,
                modified_at TEXT,
                scanned_at TEXT NOT NULL,
                UNIQUE(project_id, path),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            )
            """
        )


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def windows_logical_compare(left, right):
    return ctypes.windll.shlwapi.StrCmpLogicalW(str(left), str(right))


def parse_time(value):
    try:
        return datetime.strptime(value or "", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return datetime.min


def sort_file_rows(rows, column, ascending):
    def compare(left, right):
        if column == "modified_at":
            left_time = parse_time(left.get("modified_at"))
            right_time = parse_time(right.get("modified_at"))
            result = (left_time > right_time) - (left_time < right_time)
            if result == 0:
                result = windows_logical_compare(left.get("file_name", ""), right.get("file_name", ""))
        else:
            result = windows_logical_compare(left.get("file_name", ""), right.get("file_name", ""))
        return result if ascending else -result

    return sorted(rows, key=cmp_to_key(compare))


def sort_arrow(active_column, ascending, column):
    if active_column != column:
        return ""
    return " ▲" if ascending else " ▼"


class ProjectDialog(Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("新建项目")
        self.resizable(False, False)
        self.result = None

        self.name_var = StringVar()
        self.path_var = StringVar()

        body = Frame(self, padx=14, pady=14)
        body.pack(fill=BOTH, expand=True)

        Label(body, text="项目名称").grid(row=0, column=0, sticky="w", pady=4)
        Entry(body, textvariable=self.name_var, width=44).grid(row=0, column=1, sticky="ew", pady=4)

        Label(body, text="项目文件夹").grid(row=1, column=0, sticky="w", pady=4)
        Entry(body, textvariable=self.path_var, width=44).grid(row=1, column=1, sticky="ew", pady=4)
        Button(body, text="选择", command=self.choose_path).grid(row=1, column=2, padx=(8, 0), pady=4)

        actions = Frame(body)
        actions.grid(row=2, column=0, columnspan=3, sticky="e", pady=(12, 0))
        Button(actions, text="取消", command=self.destroy).pack(side=LEFT, padx=4)
        Button(actions, text="创建", command=self.submit).pack(side=LEFT, padx=4)

        self.transient(parent)
        self.grab_set()
        self.wait_visibility()
        self.focus()

    def choose_path(self):
        path = filedialog.askdirectory(title="选择项目文件夹")
        if path:
            self.path_var.set(path)

    def submit(self):
        name = self.name_var.get().strip()
        root_path = self.path_var.get().strip()
        if not name:
            messagebox.showwarning("缺少项目名称", "请填写项目名称。")
            return
        if not root_path:
            messagebox.showwarning("缺少项目文件夹", "请选择项目文件夹。")
            return
        Path(root_path).mkdir(parents=True, exist_ok=True)
        self.result = {"name": name, "root_path": str(Path(root_path).resolve())}
        self.destroy()


class CommitDialog(Toplevel):
    def __init__(self, parent, auto_note):
        super().__init__(parent)
        self.title("提交版本")
        self.resizable(False, False)
        self.result = None
        self.note_var = StringVar()

        body = Frame(self, padx=14, pady=14)
        body.pack(fill=BOTH, expand=True)

        Label(body, text="自动备注").grid(row=0, column=0, sticky="w", pady=4)
        Label(body, text=auto_note, width=48, anchor="w").grid(row=0, column=1, sticky="ew", pady=4)

        Label(body, text="补充说明").grid(row=1, column=0, sticky="w", pady=4)
        Entry(body, textvariable=self.note_var, width=50).grid(row=1, column=1, sticky="ew", pady=4)

        actions = Frame(body)
        actions.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        Button(actions, text="取消", command=self.destroy).pack(side=LEFT, padx=4)
        Button(actions, text="提交", command=self.submit).pack(side=LEFT, padx=4)

        self.transient(parent)
        self.grab_set()
        self.wait_visibility()
        self.focus()

    def submit(self):
        self.result = self.note_var.get().strip()
        self.destroy()


class ProjectManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("土木工程设计文件管理器")
        self.root.geometry("1020x680")
        self.selected_project_id = None
        self.files_by_tree_id = {}
        self.version_by_list_index = {}
        self.viewing_version = None
        self.file_sort_column = "file_name"
        self.file_sort_ascending = True
        self.remark_editor = None
        self.status_var = StringVar(value="就绪")

        self.build_menu()
        self.build_layout()
        self.load_projects()

    def build_menu(self):
        menu = Menu(self.root)
        file_menu = Menu(menu, tearoff=0)
        file_menu.add_command(label="新建项目", command=self.create_project)
        file_menu.add_command(label="打开项目文件夹", command=self.open_project_folder)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.root.destroy)
        menu.add_cascade(label="文件", menu=file_menu)
        self.root.config(menu=menu)

    def build_layout(self):
        toolbar = Frame(self.root, padx=10, pady=8)
        toolbar.pack(side=TOP, fill=X)

        Button(toolbar, text="新建项目", command=self.create_project).pack(side=LEFT, padx=3)
        Button(toolbar, text="打开项目文件夹", command=self.open_project_folder).pack(side=LEFT, padx=3)
        Button(toolbar, text="打开文件", command=self.open_selected_file).pack(side=LEFT, padx=3)

        excel_menu = Menu(self.root, tearoff=0)
        excel_menu.add_command(label="打印所有 Excel", command=self.print_all_excel)
        excel_menu.add_command(label="打印选中 Excel", command=self.print_selected_excel)
        excel_menu.add_separator()
        excel_menu.add_command(label="前台打印（含插件的表格）", command=self.print_foreground_excel)
        Button(toolbar, text="打印 Excel ▼", command=lambda: self.show_button_menu(excel_menu)).pack(side=LEFT, padx=3)

        word_menu = Menu(self.root, tearoff=0)
        word_menu.add_command(label="打印所有 Word", command=self.print_all_word)
        word_menu.add_command(label="打印选中 Word", command=self.print_selected_word)
        Button(toolbar, text="打印 Word ▼", command=lambda: self.show_button_menu(word_menu)).pack(side=LEFT, padx=3)

        Button(toolbar, text="打印 CAD 布局", command=self.print_cad_layouts_dialog).pack(side=LEFT, padx=3)
        Button(toolbar, text="打印 CAD 图纸集", command=self.print_cad_sheetset_dialog).pack(side=LEFT, padx=3)
        Button(toolbar, text="一键打印项目", command=self.print_project_dialog).pack(side=LEFT, padx=3)

        main = ttk.Panedwindow(self.root, orient="horizontal")
        main.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))

        left = LabelFrame(main, text="项目", padx=8, pady=8)
        self.project_list = Listbox(left, width=30, height=28)
        self.project_list.pack(fill=BOTH, expand=True)
        self.project_list.bind("<<ListboxSelect>>", self.on_project_selected)
        self.project_ids = []

        file_panel = LabelFrame(main, text="文件", padx=8, pady=8)

        columns = ("file_name", "modified", "remark")
        self.file_tree = ttk.Treeview(file_panel, columns=columns, show="headings", selectmode="extended")
        self.file_tree.heading("file_name", text="文件名", command=lambda: self.set_file_sort("file_name"))
        self.file_tree.heading("modified", text="修改时间", command=lambda: self.set_file_sort("modified_at"))
        self.file_tree.heading("remark", text="备注")
        self.file_tree.column("file_name", width=330)
        self.file_tree.column("modified", width=150, anchor="center")
        self.file_tree.column("remark", width=230)
        self.file_tree.pack(fill=BOTH, expand=True)
        self.file_tree.bind("<Double-1>", self.on_file_double_click)
        self.file_tree.bind("<Configure>", self.resize_file_columns)

        version_panel = LabelFrame(main, text="版本历史", padx=8, pady=8)
        self.version_list = Listbox(version_panel, width=34, height=20)
        self.version_list.pack(fill=BOTH, expand=True)
        Button(version_panel, text="提交版本", command=self.commit_version_dialog).pack(fill=X, pady=(8, 2))
        Button(version_panel, text="查看版本文件", command=self.view_selected_version).pack(fill=X, pady=2)
        Button(version_panel, text="查看当前文件", command=self.view_current_files).pack(fill=X, pady=2)
        Button(version_panel, text="恢复整个版本", command=self.restore_selected_version).pack(fill=X, pady=2)
        Button(version_panel, text="恢复选中文件", command=self.restore_selected_version_files).pack(fill=X, pady=2)
        Button(version_panel, text="导出旧版本", command=self.export_selected_version).pack(fill=X, pady=2)

        main.add(left, weight=0)
        main.add(file_panel, weight=1)
        main.add(version_panel, weight=0)
        self.update_file_headings()

        status = Label(self.root, textvariable=self.status_var, anchor="w", padx=10, pady=5)
        status.pack(fill=X)

    def show_button_menu(self, menu):
        x = self.root.winfo_pointerx()
        y = self.root.winfo_pointery()
        menu.tk_popup(x, y)

    def set_file_sort(self, column):
        if self.file_sort_column == column:
            self.file_sort_ascending = not self.file_sort_ascending
        else:
            self.file_sort_column = column
            self.file_sort_ascending = True
        if self.viewing_version:
            self.show_version_files(self.viewing_version)
        else:
            self.refresh_files()

    def update_file_headings(self):
        file_arrow = sort_arrow(self.file_sort_column, self.file_sort_ascending, "file_name")
        time_arrow = sort_arrow(self.file_sort_column, self.file_sort_ascending, "modified_at")
        self.file_tree.heading("file_name", text=f"文件名{file_arrow}", command=lambda: self.set_file_sort("file_name"))
        self.file_tree.heading("modified", text=f"修改时间{time_arrow}", command=lambda: self.set_file_sort("modified_at"))

    def resize_file_columns(self, _event=None):
        width = max(self.file_tree.winfo_width() - 24, 300)
        modified_width = 150
        remark_width = max(160, int((width - modified_width) * 0.36))
        file_width = max(180, width - modified_width - remark_width)
        self.file_tree.column("file_name", width=file_width, stretch=True)
        self.file_tree.column("modified", width=modified_width, stretch=False)
        self.file_tree.column("remark", width=remark_width, stretch=True)

    def load_projects(self):
        self.project_list.delete(0, END)
        self.project_ids = []
        with connect_db() as conn:
            rows = conn.execute("SELECT id, name, root_path FROM projects ORDER BY created_at DESC").fetchall()
        for project_id, name, root_path in rows:
            self.project_ids.append(project_id)
            self.project_list.insert(END, f"{name}\n{root_path}")
        if rows:
            self.project_list.selection_set(0)
            self.on_project_selected()

    def selected_project(self):
        if self.selected_project_id is None:
            return None
        with connect_db() as conn:
            row = conn.execute(
                "SELECT id, name, root_path FROM projects WHERE id = ?", (self.selected_project_id,)
            ).fetchone()
        if not row:
            return None
        return {"id": row[0], "name": row[1], "root_path": row[2]}

    def on_project_selected(self, _event=None):
        selected = self.project_list.curselection()
        if not selected:
            return
        self.selected_project_id = self.project_ids[selected[0]]
        self.scan_selected_project(show_message=False)
        self.load_versions()

    def create_project(self):
        dialog = ProjectDialog(self.root)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        with connect_db() as conn:
            conn.execute(
                "INSERT INTO projects (name, root_path, created_at) VALUES (?, ?, ?)",
                (dialog.result["name"], dialog.result["root_path"], now_text()),
            )
        self.status_var.set(f"已创建项目：{dialog.result['name']}")
        self.load_projects()

    def scan_selected_project(self, show_message=False):
        project = self.selected_project()
        if not project:
            return
        root_path = Path(project["root_path"])
        if not root_path.exists():
            messagebox.showerror("目录不存在", f"项目文件夹不存在：{root_path}")
            return

        found = 0
        scanned_paths = set()
        scanned_at = now_text()
        with connect_db() as conn:
            for path in root_path.rglob("*"):
                if not path.is_file():
                    continue
                if is_inside_version_store(root_path, path):
                    continue
                extension = path.suffix.lower()
                if extension not in FILE_EXTENSIONS:
                    continue
                scanned_paths.add(str(path))
                stat = path.stat()
                conn.execute(
                    """
                    INSERT INTO files (
                        project_id, path, relative_path, file_name, extension, file_type,
                        size_bytes, modified_at, scanned_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(project_id, path) DO UPDATE SET
                        relative_path = excluded.relative_path,
                        file_name = excluded.file_name,
                        extension = excluded.extension,
                        file_type = excluded.file_type,
                        size_bytes = excluded.size_bytes,
                        modified_at = excluded.modified_at,
                        scanned_at = excluded.scanned_at
                    """,
                    (
                        project["id"],
                        str(path),
                        str(path.relative_to(root_path)),
                        path.name,
                        extension,
                        FILE_EXTENSIONS[extension],
                        stat.st_size,
                        datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                        scanned_at,
                    ),
                )
                found += 1

            existing = conn.execute("SELECT id, path FROM files WHERE project_id = ?", (project["id"],)).fetchall()
            for file_id, path in existing:
                if path not in scanned_paths and not Path(path).exists():
                    conn.execute("DELETE FROM files WHERE id = ?", (file_id,))

        self.refresh_files()
        self.status_var.set(f"自动扫描完成，发现 {found} 个文件。")
        if show_message:
            messagebox.showinfo("完成", f"自动扫描完成，发现 {found} 个文件。")

    def refresh_files(self):
        self.close_remark_editor(save=False)
        self.viewing_version = None
        self.file_tree.heading("remark", text="备注")
        self.update_file_headings()
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)
        self.files_by_tree_id = {}
        if self.selected_project_id is None:
            return

        with connect_db() as conn:
            rows = conn.execute(
                """
                SELECT id, file_name, file_type, modified_at, remark, relative_path, path
                FROM files
                WHERE project_id = ?
                ORDER BY file_name COLLATE NOCASE
                """,
                (self.selected_project_id,),
            ).fetchall()

        file_rows = []
        for row in rows:
            file_row = {
                "id": row[0],
                "file_name": row[1],
                "file_type": row[2],
                "modified_at": row[3] or "",
                "remark": row[4] or "",
                "relative_path": row[5],
                "path": row[6],
            }
            file_rows.append(file_row)

        for file_row in sort_file_rows(file_rows, self.file_sort_column, self.file_sort_ascending):
            tree_id = self.file_tree.insert(
                "",
                END,
                values=(file_row["file_name"], file_row["modified_at"], file_row["remark"]),
            )
            self.files_by_tree_id[tree_id] = file_row

    def load_versions(self):
        self.version_list.delete(0, END)
        self.version_by_list_index = {}
        project = self.selected_project()
        if not project:
            return
        versions = list_versions(Path(project["root_path"]))
        for index, version in enumerate(reversed(versions)):
            note = version.get("user_note") or version.get("auto_note") or ""
            label = f"v{version['version']} | {version['created_at']} | {note}"
            self.version_list.insert(END, label)
            self.version_by_list_index[index] = version

    def selected_version_summary(self):
        selected = self.version_list.curselection()
        if not selected:
            return None
        return self.version_by_list_index.get(selected[0])

    def commit_version_dialog(self):
        project = self.selected_project()
        if not project:
            messagebox.showinfo("请选择项目", "请先选择一个项目。")
            return
        root_path = Path(project["root_path"])
        preview = build_version_snapshot(root_path)
        auto_note = format_change_summary(preview["counts"])
        dialog = CommitDialog(self.root, auto_note)
        self.root.wait_window(dialog)
        if dialog.result is None:
            return
        version = commit_project_version(root_path, dialog.result, preview=preview)
        self.scan_selected_project(show_message=False)
        self.load_versions()
        self.status_var.set(f"已提交版本 v{version['version']}：{version['auto_note']}")

    def view_selected_version(self):
        project = self.selected_project()
        summary = self.selected_version_summary()
        if not project or not summary:
            messagebox.showinfo("请选择版本", "请先在版本历史中选择一个版本。")
            return
        version = load_version(Path(project["root_path"]), summary["version"])
        self.show_version_files(version)

    def view_current_files(self):
        self.scan_selected_project(show_message=False)

    def show_version_files(self, version):
        self.close_remark_editor(save=False)
        self.viewing_version = version
        self.file_tree.heading("remark", text="状态")
        self.update_file_headings()
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)
        self.files_by_tree_id = {}

        version_rows = []
        for file_info in version["files"]:
            version_rows.append(
                {
                    "file_name": file_info["relative_path"],
                    "modified_at": file_info.get("modified_at") or "",
                    "file_info": file_info,
                }
            )

        for row in sort_file_rows(version_rows, self.file_sort_column, self.file_sort_ascending):
            file_info = row["file_info"]
            modified_at = file_info.get("modified_at") or ""
            status = status_label(file_info.get("status", ""))
            tree_id = self.file_tree.insert(
                "",
                END,
                values=(file_info["relative_path"], modified_at, status),
            )
            self.files_by_tree_id[tree_id] = {
                "file_name": file_info["file_name"],
                "relative_path": file_info["relative_path"],
                "path": str(Path(self.selected_project()["root_path"]) / file_info["relative_path"]),
                "file_type": file_info.get("file_type", ""),
                "hash": file_info.get("hash"),
                "status": file_info.get("status", ""),
            }
        self.status_var.set(f"正在查看 v{version['version']}：{version.get('auto_note', '')}")

    def restore_selected_version(self):
        project = self.selected_project()
        summary = self.selected_version_summary()
        if not project or not summary:
            messagebox.showinfo("请选择版本", "请先在版本历史中选择一个版本。")
            return
        if not messagebox.askyesno("确认恢复", f"确定恢复整个项目到 v{summary['version']} 吗？当前状态会先自动备份。"):
            return
        root_path = Path(project["root_path"])
        backup_note = f"恢复前自动备份：{now_text()}"
        commit_project_version(root_path, backup_note)
        version = load_version(root_path, summary["version"])
        restore_whole_version(root_path, version)
        self.scan_selected_project(show_message=False)
        self.load_versions()
        self.status_var.set(f"已恢复整个项目到 v{summary['version']}。")
        messagebox.showinfo("完成", f"已恢复整个项目到 v{summary['version']}。")

    def restore_selected_version_files(self):
        project = self.selected_project()
        summary = self.selected_version_summary()
        rows = self.selected_file_rows()
        if not project or not summary:
            messagebox.showinfo("请选择版本", "请先选择版本并点击“查看版本文件”。")
            return
        if not rows:
            messagebox.showinfo("请选择文件", "请先在版本文件列表中选择要恢复的文件。")
            return
        root_path = Path(project["root_path"])
        version = load_version(root_path, summary["version"])
        selected_paths = {row["relative_path"] for row in rows}
        backup_note = f"恢复前自动备份：{now_text()}"
        commit_project_version(root_path, backup_note)
        restored = restore_version_files(root_path, version, selected_paths)
        self.scan_selected_project(show_message=False)
        self.load_versions()
        self.status_var.set(f"已恢复 {restored} 个文件。")
        messagebox.showinfo("完成", f"已恢复 {restored} 个文件。")

    def export_selected_version(self):
        project = self.selected_project()
        summary = self.selected_version_summary()
        if not project or not summary:
            messagebox.showinfo("请选择版本", "请先在版本历史中选择一个版本。")
            return
        output_dir = filedialog.askdirectory(title="选择旧版本导出文件夹", initialdir=project["root_path"])
        if not output_dir:
            return
        root_path = Path(project["root_path"])
        version = load_version(root_path, summary["version"])
        selected_rows = self.selected_file_rows() if self.viewing_version else []
        selected_paths = {row["relative_path"] for row in selected_rows} if selected_rows else None
        exported = export_version(root_path, version, Path(output_dir), selected_paths)
        self.status_var.set(f"已导出 {exported} 个文件。")
        messagebox.showinfo("完成", f"已导出 {exported} 个文件。")

    def selected_file_rows(self):
        selected = self.file_tree.selection()
        return [self.files_by_tree_id[item] for item in selected if item in self.files_by_tree_id]

    def on_file_double_click(self, event):
        region = self.file_tree.identify("region", event.x, event.y)
        if region != "cell":
            return
        column = self.file_tree.identify_column(event.x)
        item = self.file_tree.identify_row(event.y)
        if not item:
            return
        if self.viewing_version:
            self.open_selected_file()
            return
        if column == "#3":
            self.edit_remark_cell(item)
        else:
            self.open_selected_file()

    def edit_remark_cell(self, item):
        self.close_remark_editor(save=True)
        bbox = self.file_tree.bbox(item, "remark")
        if not bbox:
            return
        x, y, width, height = bbox
        row = self.files_by_tree_id[item]
        editor = Entry(self.file_tree)
        editor.insert(0, row["remark"])
        editor.place(x=x, y=y, width=width, height=height)
        editor.focus_set()
        editor.select_range(0, END)
        self.remark_editor = {"item": item, "entry": editor}
        editor.bind("<Return>", lambda _event: self.close_remark_editor(save=True))
        editor.bind("<Escape>", lambda _event: self.close_remark_editor(save=False))
        editor.bind("<FocusOut>", lambda _event: self.close_remark_editor(save=True))

    def close_remark_editor(self, save):
        if not self.remark_editor:
            return
        item = self.remark_editor["item"]
        entry = self.remark_editor["entry"]
        if save and item in self.files_by_tree_id:
            remark = entry.get().strip()
            row = self.files_by_tree_id[item]
            with connect_db() as conn:
                conn.execute("UPDATE files SET remark = ? WHERE id = ?", (remark, row["id"]))
            row["remark"] = remark
            values = list(self.file_tree.item(item, "values"))
            values[2] = remark
            self.file_tree.item(item, values=values)
            self.status_var.set("备注已保存。")
        entry.destroy()
        self.remark_editor = None

    def open_project_folder(self):
        project = self.selected_project()
        if not project:
            messagebox.showinfo("请选择项目", "请先选择一个项目。")
            return
        os.startfile(project["root_path"])

    def open_selected_file(self):
        rows = self.selected_file_rows()
        if len(rows) != 1:
            messagebox.showinfo("请选择一个文件", "请先选择一个文件。")
            return
        path = rows[0]["path"]
        if not Path(path).exists():
            messagebox.showerror("文件不存在", f"文件不存在：{path}")
            return
        os.startfile(path)

    def rows_by_type(self, file_type):
        return [row for row in self.files_by_tree_id.values() if row["file_type"] == file_type]

    def selected_rows_by_type(self, file_type):
        return [row for row in self.selected_file_rows() if row["file_type"] == file_type]

    def ask_output_dir(self):
        project = self.selected_project()
        initial_dir = project["root_path"] if project else str(APP_DIR)
        return filedialog.askdirectory(title="选择 PDF 输出文件夹", initialdir=initial_dir)

    def print_all_excel(self):
        self.print_excel_rows(self.rows_by_type("Excel"))

    def print_selected_excel(self):
        self.print_excel_rows(self.selected_rows_by_type("Excel"))

    def print_excel_rows(self, rows):
        if not rows:
            messagebox.showinfo("没有 Excel", "没有可打印的 Excel 文件。")
            return
        output_dir = self.ask_output_dir()
        if output_dir:
            self.run_batch_print(rows, output_dir, print_excel_to_pdf)

    def print_foreground_excel(self):
        rows = self.selected_rows_by_type("Excel")
        if not rows:
            messagebox.showinfo("请选择 Excel", "请先选择需要前台打印的含插件 Excel 文件。")
            return
        output_dir = self.ask_output_dir()
        if output_dir:
            self.run_batch_print(rows, output_dir, print_excel_with_addins_to_pdf)

    def print_all_word(self):
        self.print_word_rows(self.rows_by_type("Word"))

    def print_selected_word(self):
        self.print_word_rows(self.selected_rows_by_type("Word"))

    def print_word_rows(self, rows):
        if not rows:
            messagebox.showinfo("没有 Word", "没有可打印的 Word 文件。")
            return
        output_dir = self.ask_output_dir()
        if output_dir:
            self.run_batch_print(rows, output_dir, print_word_to_pdf)

    def print_cad_layouts_dialog(self):
        project = self.selected_project()
        if not project:
            messagebox.showinfo("请选择项目", "请先选择一个项目。")
            return
        files = filedialog.askopenfilenames(
            title="选择 CAD 文件",
            initialdir=project["root_path"],
            filetypes=[("CAD 文件", "*.dwg *.dwf"), ("DWG 文件", "*.dwg"), ("DWF 文件", "*.dwf")],
        )
        if not files:
            return
        output_dir = self.ask_output_dir()
        if output_dir:
            rows = [{"path": file, "file_name": Path(file).name} for file in files]
            self.run_batch_print(rows, output_dir, print_cad_layouts_to_pdf)

    def print_cad_sheetset_dialog(self):
        project = self.selected_project()
        if not project:
            messagebox.showinfo("请选择项目", "请先选择一个项目。")
            return
        file = filedialog.askopenfilename(
            title="选择 DSD 图纸集文件",
            initialdir=project["root_path"],
            filetypes=[("DSD 图纸集", "*.dsd")],
        )
        if not file:
            return
        output_dir = self.ask_output_dir()
        if output_dir:
            ok, message = publish_dsd_to_pdf(Path(file), Path(output_dir))
            messagebox.showinfo("CAD 图纸集打印结果", f"{Path(file).name}: {message}")
            self.status_var.set("CAD 图纸集打印完成。" if ok else "CAD 图纸集打印失败。")

    def print_project_dialog(self):
        project = self.selected_project()
        if not project:
            messagebox.showinfo("请选择项目", "请先选择一个项目。")
            return
        files = filedialog.askopenfilenames(
            title="选择要一键打印的文件",
            initialdir=project["root_path"],
            filetypes=[
                ("可打印文件", "*.xls *.xlsx *.doc *.docx *.dwg *.dwf"),
                ("Excel", "*.xls *.xlsx"),
                ("Word", "*.doc *.docx"),
                ("CAD", "*.dwg *.dwf"),
            ],
        )
        if not files:
            return
        output_dir = self.ask_output_dir()
        if not output_dir:
            return

        rows = [{"path": file, "file_name": Path(file).name, "file_type": FILE_EXTENSIONS[Path(file).suffix.lower()]} for file in files]
        excel_rows = [row for row in rows if row["file_type"] == "Excel"]
        word_rows = [row for row in rows if row["file_type"] == "Word"]
        cad_rows = [row for row in rows if row["file_type"] == "CAD"]

        results = []
        results.extend(self.collect_batch_results(excel_rows, output_dir, print_excel_to_pdf))
        results.extend(self.collect_batch_results(word_rows, output_dir, print_word_to_pdf))
        results.extend(self.collect_batch_results(cad_rows, output_dir, print_cad_layouts_to_pdf))
        self.show_print_results("一键打印结果", results)

    def run_batch_print(self, rows, output_dir, printer_func):
        results = self.collect_batch_results(rows, output_dir, printer_func)
        self.show_print_results("打印结果", results)

    def collect_batch_results(self, rows, output_dir, printer_func):
        results = []
        for row in rows:
            source = Path(row["path"])
            ok, message = printer_func(source, Path(output_dir))
            results.append((ok, f"{source.name}: {message}"))
        return results

    def show_print_results(self, title, results):
        if not results:
            messagebox.showinfo(title, "没有需要打印的文件。")
            return
        ok_count = sum(1 for ok, _message in results if ok)
        message = "\n".join(message for _ok, message in results)
        messagebox.showinfo(title, message)
        self.status_var.set(f"打印完成：成功 {ok_count} 个，失败 {len(results) - ok_count} 个。")


def version_store(root_path):
    return root_path / VERSION_DIR_NAME


def versions_dir(root_path):
    return version_store(root_path) / "versions"


def objects_dir(root_path):
    return version_store(root_path) / "objects"


def restore_trash_dir(root_path):
    return version_store(root_path) / "restore_trash"


def ensure_version_store(root_path):
    store = version_store(root_path)
    versions_dir(root_path).mkdir(parents=True, exist_ok=True)
    objects_dir(root_path).mkdir(parents=True, exist_ok=True)
    restore_trash_dir(root_path).mkdir(parents=True, exist_ok=True)
    try:
        os.system(f'attrib +h "{store}"')
    except Exception:
        pass
    return store


def is_inside_version_store(root_path, path):
    try:
        path.relative_to(version_store(root_path))
        return True
    except ValueError:
        return False


def hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def object_path(root_path, file_hash):
    return objects_dir(root_path) / file_hash[:2] / file_hash


def store_object(root_path, source_path, file_hash):
    target = object_path(root_path, file_hash)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target)
    return target


def scan_version_files(root_path):
    files = {}
    for path in root_path.rglob("*"):
        if not path.is_file():
            continue
        if is_inside_version_store(root_path, path):
            continue
        extension = path.suffix.lower()
        if extension not in FILE_EXTENSIONS:
            continue
        stat = path.stat()
        relative_path = str(path.relative_to(root_path))
        files[relative_path] = {
            "relative_path": relative_path,
            "file_name": path.name,
            "extension": extension,
            "file_type": FILE_EXTENSIONS[extension],
            "size_bytes": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "hash": hash_file(path),
            "source_path": str(path),
        }
    return files


def list_versions(root_path):
    directory = versions_dir(root_path)
    if not directory.exists():
        return []
    versions = []
    for path in directory.glob("v*.json"):
        try:
            versions.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    return sorted(versions, key=lambda item: item.get("version", 0))


def latest_version(root_path):
    versions = list_versions(root_path)
    return versions[-1] if versions else None


def load_version(root_path, version_number):
    path = versions_dir(root_path) / f"v{int(version_number):06d}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def active_file_map(version):
    if not version:
        return {}
    return {
        item["relative_path"]: item
        for item in version.get("files", [])
        if item.get("status") != "deleted"
    }


def build_version_snapshot(root_path):
    ensure_version_store(root_path)
    previous = latest_version(root_path)
    previous_files = active_file_map(previous)
    current_files = scan_version_files(root_path)
    entries = []
    counts = {"added": 0, "modified": 0, "unchanged": 0, "deleted": 0}

    for relative_path, file_info in sorted(current_files.items()):
        previous_info = previous_files.get(relative_path)
        if previous_info is None:
            status = "added"
        elif previous_info.get("hash") != file_info["hash"]:
            status = "modified"
        else:
            status = "unchanged"
        counts[status] += 1
        entries.append({**file_info, "status": status})

    for relative_path, previous_info in sorted(previous_files.items()):
        if relative_path in current_files:
            continue
        counts["deleted"] += 1
        entries.append(
            {
                "relative_path": relative_path,
                "file_name": previous_info.get("file_name", Path(relative_path).name),
                "extension": previous_info.get("extension", ""),
                "file_type": previous_info.get("file_type", ""),
                "size_bytes": previous_info.get("size_bytes", 0),
                "modified_at": previous_info.get("modified_at", ""),
                "hash": previous_info.get("hash"),
                "status": "deleted",
            }
        )

    return {"files": entries, "counts": counts}


def format_change_summary(counts):
    return (
        f"新增 {counts.get('added', 0)} 个，"
        f"修改 {counts.get('modified', 0)} 个，"
        f"删除 {counts.get('deleted', 0)} 个，"
        f"未变 {counts.get('unchanged', 0)} 个"
    )


def commit_project_version(root_path, user_note="", preview=None):
    ensure_version_store(root_path)
    snapshot = preview or build_version_snapshot(root_path)
    versions = list_versions(root_path)
    version_number = versions[-1]["version"] + 1 if versions else 1

    files = []
    for file_info in snapshot["files"]:
        item = dict(file_info)
        source_path = item.pop("source_path", None)
        if item.get("status") != "deleted" and source_path:
            store_object(root_path, Path(source_path), item["hash"])
        files.append(item)

    version = {
        "version": version_number,
        "created_at": now_text(),
        "auto_note": format_change_summary(snapshot["counts"]),
        "user_note": user_note,
        "files": files,
    }
    version_path = versions_dir(root_path) / f"v{version_number:06d}.json"
    version_path.write_text(json.dumps(version, ensure_ascii=False, indent=2), encoding="utf-8")
    return version


def status_label(status):
    labels = {
        "added": "新增",
        "modified": "修改",
        "unchanged": "未变",
        "deleted": "删除",
    }
    return labels.get(status, status)


def restore_whole_version(root_path, version):
    active_paths = {item["relative_path"] for item in version["files"] if item.get("status") != "deleted"}
    current_paths = set(scan_version_files(root_path).keys())
    trash = restore_trash_dir(root_path) / datetime.now().strftime("%Y%m%d_%H%M%S")

    for relative_path in sorted(current_paths - active_paths):
        source = root_path / relative_path
        if not source.exists():
            continue
        target = trash / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))

    return restore_version_files(root_path, version, active_paths)


def restore_version_files(root_path, version, relative_paths):
    restored = 0
    version_files = {item["relative_path"]: item for item in version["files"]}
    for relative_path in relative_paths:
        file_info = version_files.get(relative_path)
        if not file_info:
            continue
        target = root_path / relative_path
        if file_info.get("status") == "deleted":
            if target.exists():
                target.unlink()
                restored += 1
            continue
        source = object_path(root_path, file_info["hash"])
        if not source.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        os.utime(target, None)
        restored += 1
    return restored


def export_version(root_path, version, output_dir, selected_paths=None):
    exported = 0
    output_dir.mkdir(parents=True, exist_ok=True)
    selected_paths = set(selected_paths) if selected_paths else None
    for file_info in version["files"]:
        if file_info.get("status") == "deleted":
            continue
        relative_path = file_info["relative_path"]
        if selected_paths is not None and relative_path not in selected_paths:
            continue
        source = object_path(root_path, file_info["hash"])
        if not source.exists():
            continue
        target = output_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        exported += 1
    return exported


def import_win32():
    try:
        import win32com.client
    except ImportError:
        return None, "需要安装 pywin32。命令：pip install pywin32"
    return win32com.client, None


def print_excel_to_pdf(source, output_dir):
    win32com, error = import_win32()
    if error:
        return False, error

    excel = None
    workbook = None
    try:
        target = unique_pdf_path(output_dir / f"{source.stem}.pdf")
        excel = win32com.Dispatch("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        workbook = excel.Workbooks.Open(str(source), UpdateLinks=0, ReadOnly=True)
        workbook.ExportAsFixedFormat(0, str(target))
        return True, f"已后台打印全部工作表到 {target.name}"
    except Exception as exc:
        return False, f"打印失败：{exc}"
    finally:
        if workbook is not None:
            safe_com_close(workbook, save_changes=False)
        if excel is not None:
            safe_com_quit(excel)


def print_excel_with_addins_to_pdf(source, output_dir):
    win32com, error = import_win32()
    if error:
        return False, error

    excel = None
    workbook = None
    try:
        target = unique_pdf_path(output_dir / f"{source.stem}.pdf")
        excel = win32com.Dispatch("Excel.Application")
        # Some engineering calculation add-ins only initialize correctly in a visible Excel session.
        excel.Visible = True
        excel.DisplayAlerts = False
        excel.EnableEvents = True
        excel.AskToUpdateLinks = False
        enable_excel_addins(excel)
        workbook = excel.Workbooks.Open(str(source), UpdateLinks=3, ReadOnly=True)
        prepare_excel_workbook_for_pdf(excel, workbook)
        workbook.ExportAsFixedFormat(0, str(target))
        return True, f"已前台打印全部工作表到 {target.name}"
    except Exception as exc:
        return False, f"打印失败：{exc}"
    finally:
        if workbook is not None:
            safe_com_close(workbook, save_changes=False)
        if excel is not None:
            safe_com_quit(excel)


def print_word_to_pdf(source, output_dir):
    win32com, error = import_win32()
    if error:
        return False, error

    word = None
    document = None
    try:
        target = unique_pdf_path(output_dir / f"{source.stem}.pdf")
        word = win32com.Dispatch("Word.Application")
        word.Visible = False
        document = word.Documents.Open(str(source))
        document.ExportAsFixedFormat(str(target), 17)
        return True, f"已打印到 {target.name}"
    except Exception as exc:
        return False, f"打印失败：{exc}"
    finally:
        if document is not None:
            safe_com_close(document, save_changes=False)
        if word is not None:
            safe_com_quit(word)


def print_cad_layouts_to_pdf(source, output_dir):
    win32com, error = import_win32()
    if error:
        return False, error
    if source.suffix.lower() == ".dwf":
        return False, "DWF 通常不能通过 AutoCAD 布局方式打印；请使用支持 DWF 的 CAD/Design Review 打印流程。"

    autocad = None
    document = None
    printed = 0
    try:
        autocad = win32com.Dispatch("AutoCAD.Application")
        autocad.Visible = False
        document = autocad.Documents.Open(str(source))
        document.SetVariable("BACKGROUNDPLOT", 0)
        for layout in document.Layouts:
            if layout.Name.lower() == "model":
                continue
            document.ActiveLayout = layout
            safe_layout_name = sanitize_filename(layout.Name)
            target = unique_pdf_path(output_dir / f"{source.stem}_{safe_layout_name}.pdf")
            document.Plot.PlotToFile(str(target), "DWG To PDF.pc3")
            printed += 1
        return True, f"已打印 {printed} 个布局"
    except Exception as exc:
        return False, f"打印失败：请确认已安装 AutoCAD，且存在 DWG To PDF.pc3。错误：{exc}"
    finally:
        if document is not None:
            safe_com_close(document, save_changes=False)


def publish_dsd_to_pdf(source, output_dir):
    win32com, error = import_win32()
    if error:
        return False, error

    autocad = None
    document = None
    try:
        patched_dsd = patch_dsd_output_folder(source, output_dir)
        autocad = win32com.Dispatch("AutoCAD.Application")
        autocad.Visible = True
        time.sleep(1)
        try:
            autocad.DisplayAlerts = False
        except Exception:
            pass

        document = autocad.Documents.Add()
        time.sleep(1)
        send_autocad_command(document, "_FILEDIA 0 ")
        send_autocad_command(document, "_PUBLISHDIA 0 ")
        send_autocad_command(document, "_BACKGROUNDPLOT 0 ")
        send_autocad_command(document, f"_.-PUBLISH\n{patched_dsd}\n\n")
        time.sleep(10)
        return True, "已向 AutoCAD 提交图纸集发布命令，请检查输出文件夹。"
    except Exception as exc:
        return False, f"发布失败：{exc}"
    finally:
        if document is not None:
            safe_com_close(document, save_changes=False)


def patch_dsd_output_folder(source, output_dir):
    target = Path(tempfile.gettempdir()) / f"{source.stem}_pdf_{datetime.now().strftime('%Y%m%d_%H%M%S')}.dsd"
    output_dir = Path(output_dir).resolve()
    pdf_out = output_dir / f"{source.stem}.pdf"
    lines = source.read_text(encoding="gbk", errors="ignore").splitlines(keepends=True)
    patched = []
    in_target = False
    target_section_seen = False
    dwf_updated = False
    out_updated = False

    for line in lines:
        stripped = line.strip()
        upper = stripped.upper()

        if upper == "[TARGET]":
            in_target = True
            target_section_seen = True
            patched.append(line)
            continue

        if in_target and stripped.startswith("[") and upper != "[TARGET]":
            if not dwf_updated:
                patched.append(f"DWF={pdf_out}\n")
                dwf_updated = True
            if not out_updated:
                patched.append(f"OUT={output_dir}\n")
                out_updated = True
            in_target = False

        if in_target and upper.startswith("DWF="):
            patched.append(f"DWF={pdf_out}\n")
            dwf_updated = True
            continue
        if in_target and upper.startswith("OUT="):
            patched.append(f"OUT={output_dir}\n")
            out_updated = True
            continue

        patched.append(line)

    if target_section_seen and in_target:
        if not dwf_updated:
            patched.append(f"DWF={pdf_out}\n")
        if not out_updated:
            patched.append(f"OUT={output_dir}\n")

    if not target_section_seen:
        patched.extend(["\n[TARGET]\n", f"DWF={pdf_out}\n", f"OUT={output_dir}\n"])

    target.write_text("".join(patched), encoding="gbk", errors="ignore")
    return target


def send_autocad_command(document, command):
    document.SendCommand(command)
    time.sleep(0.5)


def enable_excel_addins(excel):
    try:
        for addin in excel.AddIns:
            if addin.Installed:
                addin.Installed = True
    except Exception:
        pass

    try:
        for addin in excel.COMAddIns:
            try:
                addin.Connect = True
            except Exception:
                pass
    except Exception:
        pass


def prepare_excel_workbook_for_pdf(excel, workbook):
    try:
        workbook.RefreshAll()
    except Exception:
        pass

    wait_for_excel_calculation(excel)

    try:
        excel.CalculateFullRebuild()
    except Exception:
        try:
            excel.CalculateFull()
        except Exception:
            pass

    wait_for_excel_calculation(excel)

    try:
        workbook.Save()
    except Exception:
        pass


def wait_for_excel_calculation(excel, timeout_seconds=120):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            excel.CalculateUntilAsyncQueriesDone()
        except Exception:
            pass
        try:
            # xlDone = 0. Some plugins leave this unavailable, so failures are ignored.
            if excel.CalculationState == 0:
                return
        except Exception:
            return
        time.sleep(0.5)


def safe_com_close(obj, save_changes=False):
    try:
        obj.Close(SaveChanges=save_changes)
        return
    except Exception:
        pass
    try:
        obj.Close(save_changes)
        return
    except Exception:
        pass
    try:
        obj.Close()
    except Exception:
        pass


def safe_com_quit(obj):
    try:
        obj.Quit()
    except Exception:
        pass


def unique_pdf_path(path):
    if not path.exists():
        return path
    index = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def sanitize_filename(name):
    invalid = '<>:"/\\|?*'
    return "".join("_" if char in invalid else char for char in name).strip() or "layout"


def main():
    init_db()
    root = Tk()
    try:
        root.call("tk", "scaling", 1.2)
    except Exception:
        pass
    ProjectManagerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
