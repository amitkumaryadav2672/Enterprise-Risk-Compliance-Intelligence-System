function renderInline(text) {
  const parts = String(text).split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <span key={idx}>{part}</span>;
  });
}

export default function SimpleMarkdown({ content }) {
  const lines = String(content || "").split(/\r?\n/);
  const blocks = [];
  let listItems = [];

  const flushList = (keyPrefix) => {
    if (listItems.length > 0) {
      blocks.push(
        <ul
          key={`${keyPrefix}-ul`}
          style={{ margin: "6px 0 12px", paddingLeft: 20, lineHeight: 1.6 }}
        >
          {listItems.map((item, idx) => (
            <li key={idx} style={{ marginBottom: 4 }}>
              {renderInline(item)}
            </li>
          ))}
        </ul>
      );
      listItems = [];
    }
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(`empty-${idx}`);
      return;
    }

    if (line.startsWith("### ")) {
      flushList(`h3-${idx}`);
      blocks.push(
        <h4 key={`h3-${idx}`} style={{ margin: "14px 0 6px", fontSize: 14, fontWeight: 700 }}>
          {renderInline(line.slice(4))}
        </h4>
      );
      return;
    }

    if (line.startsWith("## ") || line.startsWith("# ")) {
      flushList(`h2-${idx}`);
      const title = line.startsWith("## ") ? line.slice(3) : line.slice(2);
      blocks.push(
        <h3
          key={`h2-${idx}`}
          style={{
            margin: "16px 0 8px",
            fontSize: 15,
            fontWeight: 700,
            color: "var(--navy)",
            borderBottom: "1px solid var(--border)",
            paddingBottom: 4,
          }}
        >
          {renderInline(title)}
        </h3>
      );
      return;
    }

    if (line.startsWith("- ") || line.startsWith("* ")) {
      listItems.push(line.slice(2).trim());
      return;
    }

    flushList(`p-${idx}`);
    blocks.push(
      <p key={`p-${idx}`} style={{ margin: "6px 0 10px", lineHeight: 1.6 }}>
        {renderInline(line)}
      </p>
    );
  });

  flushList("end");
  return <div style={{ fontSize: 13.5, color: "var(--text)" }}>{blocks}</div>;
}
