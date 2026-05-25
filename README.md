# 土木工程设计文件管理器

这是一个 Windows 本地桌面程序原型，用来管理项目文件、编辑备注，并批量打印 PDF。

## 当前功能

- 新建项目，指定项目文件夹。
- 打开软件或切换项目时自动扫描项目文件夹。
- 文件列表只显示：文件名、修改时间、备注。
- 双击备注单元格可直接编辑，回车或失焦后自动保存。
- 点击“文件名”或“修改时间”表头可切换递增/递减排序，文件名使用接近 Windows 资源管理器的自然排序。
- 项目、文件、版本历史三栏之间可以拖动调整宽度。
- 项目版本管理：
  - 每个项目文件夹内自动维护隐藏版本库 `.pm_versions/`。
  - 手动提交版本，自动记录新增、修改、删除、未变文件数量。
  - 相同文件内容只保存一份，减少历史版本占用空间。
  - 可查看旧版本文件、恢复整个版本、恢复选中文件、导出旧版本。
  - 恢复前会自动提交当前状态，避免误覆盖；恢复出的文件会刷新为当前修改时间。
- 打印 Excel：
  - 打印所有 Excel。
  - 打印选中 Excel。
  - 前台打印（含插件的表格）。
  - 默认 Excel 打印使用后台快速导出，每个 Excel 会把全部工作表打印为一个 PDF。
  - 前台打印会可见方式打开 Excel、启用加载项、刷新并等待计算完成，再导出 PDF。
- 打印 Word：
  - 打印所有 Word。
  - 打印选中 Word。
- 打印 CAD 布局：
  - 选择 `.dwg` 或 `.dwf` 文件。
  - 默认打开当前项目文件夹。
  - `.dwg` 会打印除模型空间以外的全部布局。
- 打印 CAD 图纸集：
  - 选择 `.dsd` 图纸集文件并发布 PDF。
  - 程序会复制一份临时 DSD，修改其中 `[TARGET]` 段的 `DWF=` 和 `OUT=` 输出路径，然后通过 AutoCAD 的 `-PUBLISH` 命令发布。
- 一键打印项目：
  - 选择 Excel、Word、CAD 文件。
  - 依次执行 Excel、Word、CAD 布局打印。

## 运行方式

双击 `run.bat`，或在命令行中运行：

```powershell
python project_manager.py
```

如果双击后提示未找到 Python，请先安装 Python 3.10 或更新版本，并在安装时勾选 `Add python.exe to PATH`。

## PDF 打印依赖

Word / Excel 打印 PDF 需要：

- Windows 上安装 Microsoft Word / Excel。
- Python 环境安装 `pywin32`。
- 含插件计算的表格请使用 Excel 菜单里的“前台打印（含插件的表格）”。

DWG 布局打印和 DSD 发布需要：

- Windows 上安装 AutoCAD。
- AutoCAD 中存在 `DWG To PDF.pc3` 打印配置。
- Python 环境安装 `pywin32`。
- DSD 发布使用 AutoCAD 本体发布，不再依赖 `accoreconsole.exe`。

安装 pywin32：

```powershell
pip install pywin32
```
