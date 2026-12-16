import { BookMarked, Loader2 } from 'lucide-react';
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { fetchUnits } from './api/backendClient';
import {
  isRegisteredModuleType,
  MODULE_REGISTRY,
  MODULE_TYPE_LABELS,
  type ModuleType,
} from './modules/registry';
import type { UnitSummary } from './types/agentUi';

const FALLBACK_UNITS: UnitSummary[] = [
  {
    unitId: 'unit-3',
    code: 'Unit 3',
    title: 'Unit 3 · Social Media',
    description: '社交媒体英语写作课堂',
    moduleType: 'writing',
    kpCount: 12,
    isDefault: true,
  },
  {
    unitId: 'unit-1',
    code: 'Unit 1',
    title: 'Campus Morning & English Reading Club',
    description: '校园英语听说读伴学',
    moduleType: 'listening_speaking',
    kpCount: 6,
    isDefault: false,
  },
];

// Cache lazy components per registered moduleType so switching units never recreates lazy wrappers
const LAZY_MODULES = Object.fromEntries(
  (Object.keys(MODULE_REGISTRY) as ModuleType[]).map((key) => [
    key,
    lazy(MODULE_REGISTRY[key]),
  ]),
) as Record<ModuleType, ReturnType<typeof lazy<Awaited<ReturnType<(typeof MODULE_REGISTRY)[ModuleType]>>['default']>>>;

function resolveInitialUnitId(): string {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = params.get('unit');
  if (fromQuery) return fromQuery;
  if (window.location.pathname === '/prototype') return 'unit-1';
  return 'unit-3';
}

export function App() {
  const [units, setUnits] = useState<UnitSummary[]>(FALLBACK_UNITS);
  const [activeUnitId, setActiveUnitId] = useState<string>(() => resolveInitialUnitId());

  useEffect(() => {
    let active = true;
    void fetchUnits()
      .then((res) => {
        if (!active || !res.units?.length) return;
        setUnits(res.units);
        setActiveUnitId((prev) =>
          res.units.some((u) => u.unitId === prev)
            ? prev
            : res.defaultUnitId || res.units[0].unitId,
        );
      })
      .catch(() => {
        // Keep FALLBACK_UNITS when backend is starting up
      });
    return () => {
      active = false;
    };
  }, []);

  const activeUnit = useMemo(
    () => units.find((u) => u.unitId === activeUnitId) ?? units[0],
    [activeUnitId, units],
  );

  const handleSelectUnit = (unitId: string) => {
    setActiveUnitId(unitId);
    const nextUrl = unitId === 'unit-3' ? '/' : `/?unit=${encodeURIComponent(unitId)}`;
    try {
      window.history.replaceState(null, '', nextUrl);
    } catch {
      // Ignore history restriction in sandboxed frames
    }
  };

  const ActiveModule = isRegisteredModuleType(activeUnit.moduleType)
    ? LAZY_MODULES[activeUnit.moduleType]
    : null;

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden">
      {/* Unified Course / Unit Registry Switcher Shell */}
      <div
        data-testid="course-unit-switcher"
        className="z-40 flex h-10 shrink-0 items-center justify-between gap-2 border-b border-[#e5e4dd] bg-[#f6f5ef] px-3 text-xs text-[#1b3741] sm:px-5"
      >
        <div className="flex min-w-0 items-center gap-2.5 overflow-x-auto">
          <span className="inline-flex shrink-0 items-center gap-1.5 font-semibold text-[#516667]">
            <BookMarked className="h-3.5 w-3.5 text-[#116859]" />
            课程单元
          </span>
          <div className="flex items-center gap-1.5">
            {units.map((u) => {
              const active = u.unitId === activeUnit.unitId;
              const typeLabel = MODULE_TYPE_LABELS[u.moduleType] ?? u.moduleType;
              return (
                <button
                  key={u.unitId}
                  type="button"
                  data-testid={`switch-unit-${u.unitId}`}
                  onClick={() => handleSelectUnit(u.unitId)}
                  className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-full px-3 text-xs font-semibold transition ${
                    active
                      ? 'bg-[#116859] text-white shadow-2xs'
                      : 'border border-[#dcdbd2] bg-white text-[#35525a] hover:border-[#116859]/50 hover:bg-[#e1f1e9] hover:text-[#116859]'
                  }`}
                >
                  <span>{u.code}</span>
                  <span>{typeLabel}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Active Course Module Canvas */}
      <div className="min-h-0 flex-1 overflow-y-auto bg-[#f6f5ef]">
        {ActiveModule ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center gap-2 bg-[#f6f5ef] text-xs text-[#516667]">
                <Loader2 className="h-4 w-4 animate-spin text-[#116859]" />
                <span>正在加载课程模块（{activeUnit.code}）...</span>
              </div>
            }
          >
            <ActiveModule
              key={activeUnit.unitId}
              unit={activeUnit}
              units={units}
              onSelectUnit={handleSelectUnit}
            />
          </Suspense>
        ) : (
          <div className="flex h-full items-center justify-center bg-[#f6f5ef] p-6 text-xs text-[#516667]">
            未注册的课型模板：<code>{activeUnit.moduleType}</code>，请在{' '}
            <code>frontend/src/modules/registry.ts</code> 中添加映射。
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
