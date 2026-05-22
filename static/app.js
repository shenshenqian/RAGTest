const uploadForm = document.querySelector("#uploadForm");
const fileInput = document.querySelector("#fileInput");
const askForm = document.querySelector("#askForm");
const queryInput = document.querySelector("#queryInput");
const answerBox = document.querySelector("#answer");
const documentList = document.querySelector("#documentList");

async function loadDocuments() {
  const response = await fetch("/api/documents");
  const data = await response.json();
  documentList.innerHTML = "";

  if (!data.documents.length) {
    const empty = document.createElement("li");
    empty.textContent = "暂无文档";
    documentList.appendChild(empty);
    return;
  }

  for (const doc of data.documents) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    const meta = document.createElement("span");
    title.textContent = doc.name;
    meta.textContent = `${doc.chunks} 个文本块`;
    item.append(title, meta);
    documentList.appendChild(item);
  }
}

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = fileInput.files[0];
  if (!file) {
    showMessage("请选择一个文档。", true);
    return;
  }

  const formData = new FormData();
  formData.append("file", file);
  showMessage("正在建立索引...");

  const response = await fetch("/api/upload", {
    method: "POST",
    body: formData,
  });
  const data = await response.json();

  if (!response.ok) {
    showMessage(data.error || "上传失败。", true);
    return;
  }

  fileInput.value = "";
  showMessage(`已索引 ${data.name}，共 ${data.chunks} 个文本块。`);
  await loadDocuments();
});

askForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    showMessage("请输入问题。", true);
    return;
  }

  showMessage("正在检索...");
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });
  const data = await response.json();

  if (!response.ok) {
    showMessage(data.error || "提问失败。", true);
    return;
  }

  renderAnswer(data);
});

function renderAnswer(data) {
  answerBox.className = "answer";
  answerBox.innerHTML = "";
  const answer = document.createElement("div");
  answer.textContent = data.answer;
  answerBox.appendChild(answer);

  if (data.used_model) {
    const model = document.createElement("p");
    model.textContent = `模型：${data.used_model}`;
    answerBox.appendChild(model);
  }

  if (data.sources?.length) {
    const list = document.createElement("div");
    list.className = "source-list";
    data.sources.forEach((source, index) => {
      const card = document.createElement("article");
      card.className = "source";
      const title = document.createElement("strong");
      const text = document.createElement("p");
      title.textContent = `[${index + 1}] ${source.document} · chunk ${source.chunk_index} · score ${source.score}`;
      text.textContent = source.text;
      card.append(title, text);
      list.appendChild(card);
    });
    answerBox.appendChild(list);
  }
}

function showMessage(message, isError = false) {
  answerBox.className = `answer ${isError ? "error" : "empty"}`;
  answerBox.textContent = message;
}

loadDocuments().catch(() => showMessage("文档列表加载失败。", true));
