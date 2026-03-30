import { useState } from 'react';
import { Input, Tabs } from 'antd';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const { TextArea } = Input;

interface MarkdownEditorProps {
  value?: string;
  onChange?: (value: string) => void;
  placeholder?: string;
  rows?: number;
}

export default function MarkdownEditor({ value = '', onChange, placeholder, rows = 10 }: MarkdownEditorProps) {
  const [activeTab, setActiveTab] = useState('edit');

  return (
    <Tabs activeKey={activeTab} onChange={setActiveTab} size="small" items={[
      {
        key: 'edit',
        label: '编辑',
        children: (
          <TextArea
            value={value}
            onChange={(e) => onChange?.(e.target.value)}
            placeholder={placeholder}
            rows={rows}
            style={{ fontFamily: 'monospace' }}
          />
        ),
      },
      {
        key: 'preview',
        label: '预览',
        children: (
          <div style={{ border: '1px solid #d9d9d9', borderRadius: 6, padding: 16, minHeight: rows * 22, overflow: 'auto' }}>
            {value ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{value}</ReactMarkdown> : <span style={{ color: '#bbb' }}>暂无内容</span>}
          </div>
        ),
      },
    ]} />
  );
}
