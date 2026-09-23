// Frontend/src/components/PromptChips.jsx
import React from 'react';
import './PromptChips.css';

export default function PromptChips({ onSelect, locale = 'vi', visible = true }) {
  if (!visible) return null;

  // Every query here is verified to return data against the real MES pipeline
  // (do not add "sample" questions the planner cannot answer).
  const prompts = locale === 'vi' ? [
    { id: 1, icon: '📊', text: 'Thống kê sản lượng tháng này theo line' },
    { id: 2, icon: '⚠️', text: 'Top 5 lỗi nhiều nhất từ đầu năm' },
    { id: 3, icon: '📈', text: 'OEE theo line tháng này' },
    { id: 4, icon: '⏱️', text: 'Loss time line theo ca tháng này' },
    { id: 5, icon: '🎯', text: 'Tỷ lệ đạt kế hoạch tháng này' },
    { id: 6, icon: '📉', text: 'Tỷ lệ lỗi theo line từ đầu năm' },
  ] : [
    { id: 1, icon: '📊', text: 'Production by line this month' },
    { id: 2, icon: '⚠️', text: 'Top 5 defects year-to-date' },
    { id: 3, icon: '📈', text: 'OEE by line this month' },
    { id: 4, icon: '⏱️', text: 'Line loss time by shift this month' },
    { id: 5, icon: '🎯', text: 'Plan achievement this month' },
    { id: 6, icon: '📉', text: 'Defect rate by line year-to-date' },
  ];

  return (
    <div className="prompt-chips-container">
      <div className="prompt-chips-label">
        {locale === 'vi' ? '💡 Gợi ý câu hỏi:' : '💡 Suggested queries:'}
      </div>
      <div className="prompt-chips-grid">
        {prompts.map(prompt => (
          <button
            key={prompt.id}
            className="prompt-chip"
            onClick={() => onSelect(prompt.text)}
          >
            <span className="prompt-chip-icon">{prompt.icon}</span>
            <span className="prompt-chip-text">{prompt.text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
