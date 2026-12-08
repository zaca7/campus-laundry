# UML 工具使用手册（PlantUML + VS Code）


---

## 1. 工具简介

本课程使用 **PlantUML** 绘制 UML 图（用例图、滥用用例图、活动图、类图、时序图、组件图、部署图、状态图）。PlantUML 用**文本源码**描述图形、编译生成图片，优点：

- 源码是纯文本 `.puml` 文件，可提交进 Git 仓库，改动历史可追溯，组内协作走正常分支流程；
- 改图就是改文字，能快速调整并重新导出。

编辑器使用 **VS Code + PlantUML 扩展（发布者 jebbs）**，渲染采用**本地 Java** 方式，不依赖网络。

---

## 2. 安装步骤

### 2.1 安装 VS Code

1. 访问 <https://code.visualstudio.com>，下载 Windows 用户安装包；
2. 安装时建议勾选"添加到 PATH"以及"通过 Code 打开文件和文件夹"右键菜单项；
3. 已安装的可跳过，近三年内的版本均满足要求。

### 2.2 安装 Java 运行时（Temurin 17 JRE）

本地渲染需要 Java。**只装 JRE 即可，不需要完整 JDK。**

1. 打开 <https://adoptium.net/temurin/releases/?version=17>；
2. 选择操作系统 Windows、架构 x64、包类型 **JRE** 的 `.msi` 安装包下载；
3. 双击安装，安装向导的 Features 页面**务必勾选以下两项**：
   - **Add to PATH**（让命令行能直接运行 `java`）；
   - **Set JAVA_HOME**（推荐勾选）；
4. 验证安装：`Win + R` 输入 `cmd` 回车，在命令行执行：

   ```bat
   java -version
   ```

   看到 `openjdk version "17.x"` 字样即为成功；
5. 若提示"'java' 不是内部或外部命令"：重新运行 msi 安装包 → 选 Modify → 勾选 PATH 相关选项 → **重开一个新的命令行窗口**再验证（旧窗口不会继承新 PATH）。

> **重要**：如果 VS Code 在安装 Java 之前就已经打开，装完后请**重启 VS Code**，或按第 3.1 节在 settings.json 中显式指定 `"plantuml.java"` 绝对路径——否则扩展进程拿不到新的 PATH，预览会一直空白且没有任何报错。

> **macOS 用户**：同一页面下载 macOS（Intel 选 x64、Apple 芯片选 AArch64）的 `.pkg` 安装包，安装完成后在终端执行 `java -version` 验证。后续 VS Code 设置与本手册完全一致。

### 2.3 安装 PlantUML 扩展

1. 打开 VS Code，点击左侧活动栏"扩展"图标（快捷键 `Ctrl+Shift+X`）；
2. 搜索框输入 `PlantUML`；
3. **认准发布者为 jebbs**、名称为 PlantUML 的那一款（安装量最大），点击"安装"；
4. 该插件自带 plantuml.jar，**无需单独下载 PlantUML 本体，也无需安装 Graphviz**（第 3 节的 smetana 参数已解决布局问题）。

> 搜索结果里还有其他名字相似的扩展（多为简易预览或纯语法高亮），不要选错。

---

## 3. VS Code 用户参数设置

### 3.1 打开设置文件

按 `Ctrl+Shift+P` 打开命令面板，输入并选择 **Preferences: Open User Settings (JSON)**，即可打开用户全局设置文件 `settings.json`（Windows 下位于 `%APPDATA%\Code\User\settings.json`）。在其中加入以下配置；若文件中已有其他配置项，注意用逗号正确拼接。

```jsonc
{
  // —— PlantUML 本地渲染核心配置 ——
  "plantuml.render": "Local",            // 枚举值固定为 Local / PlantUMLServer，首字母必须大写
  //"plantuml.java": "C:\\Program Files\\Eclipse Adoptium\\jdk-17.0.21.10002-hotspot\\bin\\java.exe",
  // 显式指定 java 绝对路径；留空则取 PATH 中的 java——若 VS Code 在安装 Java 之前就已启动，会取不到（见 3.4）

  "plantuml.args": ["-Playout=smetana"], // 使用内置 Smetana 布局引擎，免装 Graphviz

  // —— 仓库目录约定（与课程 Git 规范一致）——
  "plantuml.diagramsRoot": "docs",       // .puml 源码所在目录（相对工作区根目录）
  "plantuml.exportOutDir": "docs/img",   // 导出图片的输出目录
  "plantuml.exportSubfolder": false,     // 不按格式建子文件夹，png 直接落在 docs/img
  "plantuml.previewFileType": "png"      // 预览图片格式
}
```

> 说明：VS Code 的 settings.json 支持注释（JSONC 格式），上面代码中的 `//` 注释可以保留；若粘贴到其他严格 JSON 环境，请先删掉注释。

注意：

**JSON 语法错误会让整段配置失效**，常见错误有三种，任何一种都会让 VS Code 丢弃这段配置并回退到默认值（默认即 server 模式）：
   - 配置块被直接粘到文件**末尾**，出现两层 `{ }` 嵌套——正确做法是把各项合并进**最外层唯一的一对大括号**里；
   - 相邻配置项之间**漏写或多写逗号**；
   - 使用了**中文引号** `“ ”` 而非英文引号 `" "`。

### 3.2 参数对照表

| 参数 | 作用 | 推荐值 | 说明 |
|------|------|--------|------|
| `plantuml.render` | 渲染方式 | `"Local"` | 枚举值只有 `Local` / `PlantUMLServer` 两个，**首字母必须大写**；写成小写 `local` 视为无效，插件退回在线模式 |
| `plantuml.args` | 传给 PlantUML 的额外参数 | `["-Playout=smetana"]` | 内置布局引擎。**漏掉此项，画组件图/部署图时会报缺 Graphviz 的错误** |
| `plantuml.java` | java 可执行文件路径 | java.exe 绝对路径 | 留空取 PATH 中的 java；VS Code 在装 Java 之前启动过则取不到，表现为预览空白且无日志 |
| `plantuml.jar` | plantuml.jar 路径 | 默认插件自带 | 一般不用改 |
| `plantuml.diagramsRoot` | 源码根目录 | `"docs"` | 相对当前工作区根目录 |
| `plantuml.exportOutDir` | 导出输出目录 | `"docs/img"` | 导出的 PNG 与 `.puml` 源码成对入库 |
| `plantuml.exportSubfolder` | 导出时建子文件夹 | `false` | `true` 时会在输出目录下再按格式建子目录 |
| `plantuml.previewFileType` | 预览格式 | `"png"` | 也可选 `"svg"`，矢量放大更清晰 |
| `plantuml.exportFormat` | 批量导出格式 | `"png"` | 供"导出工作区图表"命令使用 |
| `plantuml.server` | 在线渲染服务器地址 | `https://www.plantuml.com/plantuml` | 仅 `PlantUMLServer` 模式使用 |

### 3.3 备用方案：切换在线服务器渲染

个别电脑 Java 始终装不好时，临时改两行即可切换为在线渲染（需联网）：

```jsonc
"plantuml.render": "PlantUMLServer",
"plantuml.server": "https://www.plantuml.com/plantuml"
```

问题解决后建议改回 `"Local"`，避免课堂实践和答辩现场依赖网络。


---

## 4. 环境验收（两分钟自查）

完成第 2、3 节后，请立即按以下步骤验收，**两条都通过才算环境就绪**：

1. 在课程仓库（或任意练习文件夹）新建 `docs` 目录，并在其中新建文件 `use-case-test.puml`；
2. 粘贴以下源码（注意： 粘贴md源文件中的源码，删除md预览区第一行的警告信息）

```plantuml
@startuml
left to right direction
actor "普通员工" as Emp
actor "系统管理员" as Admin
rectangle "企业管理系统" {
  usecase "登录/登出" as UC1
  usecase "提交请假申请" as UC3
  usecase "查看审计日志" as UC9
}
Emp --> UC1
Emp --> UC3
Admin --> UC9
@enduml
```

3. 将光标保持在 `@startuml` … `@enduml` 之间，按 **`Alt+D`**，右侧应弹出预览：两个小人（actor）、三个椭圆（用例）、系统边框；
4. 按 `F1` 打开命令面板，执行 **PlantUML: Export Current Diagram**，选择 png 格式，确认 `docs/img/` 目录下生成了图片文件。

验收标准：**`Alt+D` 能出图、Export 能落盘。** 两条都通过后，请把 `docs/` 连同生成的图片提交到小组仓库，作为环境就绪的凭证。

---

## 5. 日常使用

### 5.1 实时预览

- 快捷键 `Alt+D`：预览**光标所在位置**的图；
- 一个 `.puml` 文件里可以写多对 `@startuml ... @enduml`（即多张图），光标放在哪张图内就预览哪张图；
- 修改源码后预览自动刷新（默认开启 watch）。

### 5.2 导出图片

| 操作 | 方式 | 用途 |
|------|------|------|
| 导出当前图 | `F1` → **PlantUML: Export Current Diagram** | 日常画完一张导一张 |
| 批量导出全工作区 | `F1` → **PlantUML: Export Workspace Diagrams** | 组长合并文档前全量重导，保证 `docs/img` 与源码同步 |

### 5.3 与 Git 仓库配合(规范建议)

- `.puml` 源码放仓库 `docs/` 目录，导出的 PNG 放 `docs/img/`，**成对提交**；
- 每次修改设计图，源码与图片放进**同一个 commit**，保证任意历史版本图文一致；
- 项目文档（Word / Markdown）中插图引用 `docs/img/` 下的导出文件，图名与源码文件名对应（如 `use-case.puml` ↔ `use-case.png`）。

---

## 6. 常见问题排查（FAQ）

| 现象 | 原因 | 解决办法 |
|------|------|----------|
| 执行 Export 提示 `No text document to export` | 执行命令那一刻焦点不在 `.puml` 编辑器上（例如停在预览面板或下方输出面板），插件找不到要导出的文本 | 先点击 `test.puml` 的代码区、把光标放进文件内，再执行 **PlantUML: Export Current Diagram**；或改用 **PlantUML: Export Workspace Diagrams**（不依赖光标位置，按 `exportOutDir` 配置批量导出到 `docs/img/`） |
| 预览空白，且输出的 PlantUML 通道也**没有任何日志** | 插件根本没执行渲染：扩展未正确安装/启用、命令未真正触发，或 webview 异常 | ① `F1` 输入 `PlantUML`，确认命令列表里存在 **PlantUML: Preview Current Diagram** 并手动执行；② 扩展面板确认 jebbs.plantuml 已安装且已启用，必要时卸载重装后 `F1` 执行 **Reload Window**；③ 终极绕开法：命令行执行 `java -jar plantuml.jar -charset UTF-8 -tpng test.puml`，同目录生成 png 即证明本地渲染链路是通的，问题锁定在插件配置 |
| 输出面板报 `ENOENT: no such file or directory, stat '...\docs'`，预览空白 | 设置了 `"plantuml.diagramsRoot": "docs"`，但当前工作区里**没有 docs 文件夹**，插件启动预览时扫描图表列表即中断 | 二选一：①（推荐，符合课程仓库规范）在工作区根目录新建 `docs` 文件夹，把 `.puml` 文件移进去再预览；② 临时方案：把 settings.json 中该行改为 `"plantuml.diagramsRoot": "."`（或直接删除该行），保存后重按 `Alt+D` |
| 预览报 "Cannot find Java" | java 不在 PATH 中 | 在设置中加 `"plantuml.java"` 指向 java.exe 绝对路径（见 3.2 表） |
| 已装 Java，但 Local 模式预览仍空白且无任何日志 | VS Code 是在安装 Java、更新 PATH **之前**启动的，扩展进程内取不到新 PATH，按默认值找 java 失败 | 在 settings.json 显式设置 `"plantuml.java"` 为 java.exe 绝对路径（见 3.1），保存后 `Alt+D` 重试；必要时 `F1` 执行 **Reload Window** |
| 画组件图/部署图报缺 Graphviz / dot 的错误 | 漏了 smetana 参数 | `plantuml.args` 加入 `"-Playout=smetana"` |
| 中文显示为方块或乱码 | 源码文件编码不是 UTF-8 | 点击 VS Code 右下角编码指示 → "通过编码保存" → 选 UTF-8 |
| `Alt+D` 无反应或预览空白 | 光标不在图内；或缺 `@startuml/@enduml` | 光标移入图内；补全起止标记 |
| `java -version` 显示的是 1.8 等旧版本 | 电脑上残留旧 Java | 安装 17 后用 `"plantuml.java"` 指向新 java.exe；或调整 PATH 顺序 |
| 源码明显正确却渲染报错 | 渲染缓存异常 | 重启 VS Code 再试 |
| 单张图元素太多、布局拥挤 | 图的粒度过大 | 拆分为多张图（如组件图按模块拆分），也更符合文档排版需要 |

仍无法解决时：把报错截图 + `.puml` 源码发到课程群，注明操作系统与 Java 版本（`java -version` 输出）。

---

## 7. 课程材料与提交规范

- **七类图源码**：见课件"小组作业考核内容及文档模板"**UML图举例**（用例图、滥用用例图、组件图、请假审批活动图、类图、登录时序图、部署图），粘贴到 `.puml` 文件即可渲染，可在本组源码基础上修改；
-  **提交规范**：每组仓库 `docs/uml/` 保存全部 `.puml` 源码、`docs/img/` 保存对应 PNG；展示前用 **Export Workspace Diagrams** 全量重导一次，确保图、码、文三者一致。
