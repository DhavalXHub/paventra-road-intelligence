import React from 'react';

export const BDA_TABS = [
  { id: 'overview',     label: 'Executive Overview' },
  { id: 'dataset',      label: 'Dataset Intelligence' },
  { id: 'damage',       label: 'Damage Analytics' },
  { id: 'processing',   label: 'Big Data Processing' },
  { id: 'insights',     label: 'Advanced Insights' },
  { id: 'benchmark',    label: 'Benchmarking' },
  { id: 'live',         label: 'Live Analytics' },
  { id: 'explorer',     label: 'Data Explorer' },
] as const;

export type BdaTabId = typeof BDA_TABS[number]['id'];

interface BdaNavigationProps {
  active: BdaTabId;
  onChange: (id: BdaTabId) => void;
}

export function BdaNavigation({ active, onChange }: BdaNavigationProps) {
  return (
    <nav aria-label="Analytics sections" className="border-b border-gray-200 mb-5">
      <div className="flex gap-0 overflow-x-auto no-scrollbar">
        {BDA_TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => onChange(tab.id)}
            aria-current={active === tab.id ? 'page' : undefined}
            className={`
              px-4 py-2.5 text-xs font-medium whitespace-nowrap border-b-2 transition-colors
              ${active === tab.id
                ? 'border-green-700 text-green-700'
                : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'}
            `}
          >
            {tab.label}
          </button>
        ))}
      </div>
    </nav>
  );
}
