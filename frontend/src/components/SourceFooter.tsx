import { useLocation } from 'react-router-dom';
import { LICENSE_URL, SOURCE_CODE_URL } from '../lib/source';

/** Offers the corresponding source of this AGPL-3.0 application to every visitor (not shown inside the coordinator area, which has its own link). */
export function SourceFooter() {
  const { pathname } = useLocation();
  if (pathname.startsWith('/coordinator')) return null;
  return (
    <footer className="border-t border-stone-200 bg-white py-3 text-center text-[11px] text-stone-500">
      Paventra is free software under the{' '}
      <a href={LICENSE_URL} target="_blank" rel="noopener noreferrer" className="underline hover:text-stone-800">
        GNU AGPL-3.0
      </a>
      {' · '}
      <a href={SOURCE_CODE_URL} target="_blank" rel="noopener noreferrer" className="underline hover:text-stone-800">
        Source code
      </a>
      {' · '}
      <a href="/THIRD_PARTY_NOTICES.txt" className="underline hover:text-stone-800">
        Third-party notices
      </a>
    </footer>
  );
}
