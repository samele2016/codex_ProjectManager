# 会话关键信息总结

## 项目目标

开发一个 Windows 本地程序，用于管理土木工程设计文件。项目文件主要包括 DWG、DWF、DSD、PDF、Word、Excel，并支持文件备注、批量打印 PDF 和轻量版本管理。

## 当前实现

- 使用 Python Tkinter 构建本地桌面程序。
- 使用 SQLite 保存项目和文件备注等本地索引数据。
- 每次打开或切换项目时自动扫描项目文件夹。
- 文件列表显示文件名、修改时间、备注；备注可双击编辑并自动保存。
- 文件名和修改时间表头支持递增/递减排序。
- 项目、文件、版本历史三栏支持拖动调整宽度。

## PDF 打印能力

- Excel：
  - 后台打印所有 Excel。
  - 后台打印选中 Excel。
  - 前台打印含插件计算的 Excel，打印前会可见方式打开 Excel、启用加载项、刷新计算再导出 PDF。
- Word：
  - 打印所有 Word。
  - 打印选中 Word。
- CAD：
  - 打印 DWG 布局，不打印模型空间。
  - 根据 DSD 图纸集发布 PDF，使用 AutoCAD 本体和 `-PUBLISH` 命令，不依赖 `accoreconsole.exe`。
- 一键打印项目：
  - 对选中文件依次执行 Excel、Word、CAD 布局打印。

## 版本管理

- 每个项目文件夹内自动维护隐藏版本库 `.pm_versions/`。
- 手动提交版本，提交时自动生成新增、修改、删除、未变数量摘要。
- 使用 SHA-256 哈希去重保存文件内容，未变化文件不会重复存储。
- 支持查看版本文件、恢复整个版本、恢复选中文件、导出旧版本。
- 恢复前会自动提交当前状态作为备份。
- `.pm_versions/` 不参与项目文件扫描，也不会被提交进版本库。

## 重要依赖

- Python 3.10 或更新版本。
- Word/Excel 打印需要 Microsoft Office 和 `pywin32`。
- CAD 打印和 DSD 发布需要 AutoCAD 和 `pywin32`。

## 主要文件

- `project_manager.py`：主程序。
- `run.bat`：Windows 启动脚本。
- `README.md`：使用说明。
