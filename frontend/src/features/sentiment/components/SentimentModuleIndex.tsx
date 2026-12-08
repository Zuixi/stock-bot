import { MODULE_INDEX } from "../moduleTable";

export function SentimentModuleIndex() {
  return (
    <nav className="sent-index" data-testid="sentiment-module-index" aria-label="情绪分析模块索引">
      {MODULE_INDEX.map((group) => (
        <div className="sent-index__group" key={group.key}>
          <p className="sent-index__label">{group.label}</p>
          <ul className="sent-index__list">
            {group.items.map((item) => (
              <li key={item.key}>
                <a className="sent-index__link" href={`#${item.anchor}`}>{item.title}</a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
