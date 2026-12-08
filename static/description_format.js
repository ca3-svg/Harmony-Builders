"use strict";
(() => {
  const bulletStart = /^(?:[-*•◦▪‣]|\d+[.)])\s+/;

  function sentenceParts(value) {
    if ("Segmenter" in Intl) {
      try {
        return [...new Intl.Segmenter("en", {granularity: "sentence"}).segment(value)]
          .map(item => item.segment.trim()).filter(Boolean);
      } catch (_) {}
    }
    return value.match(/[^.!?]+(?:[.!?]+[”’"')\]]*)?(?:\s+|$)/g)?.map(item => item.trim()).filter(Boolean) || [value];
  }

  function splitParagraph(value) {
    const text = value.replace(/\s+/g, " ").trim();
    const sentences = sentenceParts(text);
    if (sentences.length < 3) return [{type: "paragraph", text}];
    const blocks = [];
    for (let index = 0; index < sentences.length; index += 2) {
      blocks.push({type: "paragraph", text: sentences.slice(index, index + 2).join(" ")});
    }
    return blocks;
  }

  function parse(value) {
    const text = String(value || "").replace(/\r/g, "").trim();
    if (!text) return [];
    const blocks = [];
    let paragraphLines = [];
    let listItems = [];
    const flushParagraph = () => {
      const paragraph = paragraphLines.join(" ").replace(/\s+/g, " ").trim();
      if (paragraph) blocks.push(...splitParagraph(paragraph));
      paragraphLines = [];
    };
    const flushList = () => {
      if (listItems.length) blocks.push({type: "list", items: listItems});
      listItems = [];
    };
    for (const sourceLine of text.split("\n")) {
      const line = sourceLine.trim();
      if (!line) { flushParagraph(); flushList(); continue; }
      const marker = line.match(bulletStart);
      if (marker) {
        flushParagraph();
        listItems.push(line.slice(marker[0].length).trim());
      } else {
        flushList();
        paragraphLines.push(line);
      }
    }
    flushParagraph();
    flushList();
    return blocks;
  }

  function appendLabelAndText(element, text) {
    const match = text.match(/^([^.!?:]{2,42}):\s+(.+)$/);
    if (!match) { element.textContent = text; return; }
    const label = document.createElement("strong");
    label.textContent = `${match[1]}:`;
    element.append(label, document.createTextNode(` ${match[2]}`));
  }

  function renderBlocks(blocks, className = "") {
    const root = document.createElement("div");
    root.className = `formatted-description${className ? ` ${className}` : ""}`;
    for (const block of blocks || []) {
      if (block.type === "list") {
        const list = document.createElement("ul");
        list.className = "description-feature-list";
        for (const item of block.items) {
          const li = document.createElement("li");
          appendLabelAndText(li, item);
          list.append(li);
        }
        root.append(list);
      } else {
        const paragraph = document.createElement("p");
        appendLabelAndText(paragraph, block.text);
        root.append(paragraph);
      }
    }
    return root;
  }

  window.MunzilDescriptions = {
    parse,
    render: (value, className = "") => renderBlocks(parse(value), className),
    renderBlocks
  };
})();
