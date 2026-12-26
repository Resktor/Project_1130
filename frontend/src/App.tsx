import { Loader2 } from 'lucide-react';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { isGlobalLlmEnabled, OPEN_MODEL_SETTINGS_EVENT, subscribeLlmConfig } from './agent/llmClient';
import { BACKEND_RECONNECTED_EVENT, BackendError, fetchUnits, isAbortLikeError } from './api/backendClient';
import { CourseNavigation } from './components/CourseNavigation';
import { watchAccountChange } from './modules/classroom/account';
import { ApiSettingsModal } from './components/ApiSettingsModal';
import { isRegisteredModuleType, MODULE_REGISTRY, type ModuleType } from './modules/registry';
import type { UnitSummary } from './types/agentUi';

const Classroom = lazy(() => import('./modules/classroom/Classroom'));
const embeddedTablet = !!document.querySelector('meta[name="tablet-agent"]');
const FALLBACK_UNITS: UnitSummary[] = [
  {
    unitId: 'unit-1',
    code: 'Unit 1',
    title: 'Campus Morning & English Reading Club',
    description: '校园英语听说读伴学',
    moduleType: 'listening_speaking',
    kpCount: 6,
    isDefault: false,
  },
  {
    unitId: 'unit-speaking-welcome',
    code: 'Unit 2',
    title: 'Unit 2 · 情境口语',
    description: '接待来校新生，协助选择路线',
    moduleType: 'speaking_dialogue',
    kpCount: 0,
    isDefault: false,
  },
  {
    unitId: 'unit-3',
    code: 'Unit 3',
    title: 'Unit 3 · Social Media',
    description: '社交媒体英语写作课堂',
    moduleType: 'writing',
    kpCount: 12,
    isDefault: true,
  },
];

// Cache lazy components per registered moduleType so switching units never recreates lazy wrappers
const LAZY_MODULES = Object.fromEntries(
  (Object.keys(MODULE_REGISTRY) as ModuleType[]).map((key) => [key, lazy(MODULE_REGISTRY[key])]),
) as Record<
  ModuleType,
  ReturnType<typeof lazy<Awaited<ReturnType<(typeof MODULE_REGISTRY)[ModuleType]>>['default']>>
>;

function resolveInitialUnitId(): string {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = params.get('unit');
  if (fromQuery) return fromQuery;
  if (window.location.pathname === '/prototype') return 'unit-1';
  return embeddedTablet ? 'unit-3' : 'catalog';
}

export function App() {
  const [units, setUnits] = useState<UnitSummary[]>(FALLBACK_UNITS);
  const [activeUnitId, setActiveUnitId] = useState<string>(() => resolveInitialUnitId());
  const [isModelModalOpen, setIsModelModalOpen] = useState(false);
  const [llmEnabled, setLlmEnabled] = useState<boolean>(() => isGlobalLlmEnabled());
  const [unitsBannerMessage, setUnitsBannerMessage] = useState<string | null>(null);
  const [isReconnectingUnits, setIsReconnectingUnits] = useState(false);
  const unitsReqSeqRef = useRef(0);
  const unitsAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const onOpen = () => setIsModelModalOpen(true);
    window.addEventListener(OPEN_MODEL_SETTINGS_EVENT, onOpen);
    const unsub = subscribeLlmConfig(() => {
      setLlmEnabled(isGlobalLlmEnabled());
    });
    return () => {
      window.removeEventListener(OPEN_MODEL_SETTINGS_EVENT, onOpen);
      unsub();
    };
  }, []);

  const loadUnits = useCallback(async (isManualRetry: boolean) => {
    unitsAbortRef.current?.abort();
    const controller = new AbortController();
    unitsAbortRef.current = controller;
    const seq = ++unitsReqSeqRef.current;

    if (isManualRetry) {
      setIsReconnectingUnits(true);
    }

    try {
      const res = await fetchUnits(controller.signal);
      if (seq !== unitsReqSeqRef.current) return;

      const validUnits = Array.isArray(res?.units)
        ? res.units.filter(
            (u) =>
              typeof u?.unitId === 'string' &&
              u.unitId.trim() &&
              typeof u.moduleType === 'string' &&
              u.moduleType.trim() &&
              typeof u.code === 'string' &&
              typeof u.title === 'string',
          )
        : [];
      if (!validUnits.length) {
        setUnits(FALLBACK_UNITS);
        setUnitsBannerMessage('课程列表为空：后端没有返回可用课程，已显示本地兜底课程。');
        return;
      }

      setUnits(validUnits);
      setUnitsBannerMessage(null);
      setActiveUnitId((prev) =>
        prev === 'catalog' || prev === 'records' || validUnits.some((u) => u.unitId === prev)
          ? prev
          : res.defaultUnitId && validUnits.some((u) => u.unitId === res.defaultUnitId)
            ? res.defaultUnitId
            : (validUnits.find((u) => u.isDefault)?.unitId ?? validUnits[0].unitId),
      );
      if (isManualRetry) {
        window.dispatchEvent(new CustomEvent(BACKEND_RECONNECTED_EVENT));
      }
    } catch (err) {
      if (seq !== unitsReqSeqRef.current) return;
      if (
        (err instanceof BackendError && err.kind === 'aborted') ||
        isAbortLikeError(err) ||
        (controller.signal.aborted && !(err instanceof BackendError && err.kind === 'timeout'))
      ) {
        return;
      }
      if (err instanceof BackendError && err.kind === 'timeout') {
        setUnitsBannerMessage(err.friendlyMessage);
        return;
      }
      setUnitsBannerMessage(
        '后端未连接：课程列表暂时无法更新，已显示本地兜底课程。请确认后端服务已启动，然后重试。',
      );
    } finally {
      if (seq === unitsReqSeqRef.current) {
        setIsReconnectingUnits(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadUnits(false);
    return () => {
      unitsAbortRef.current?.abort();
    };
  }, [loadUnits]);

  const activeUnit = useMemo(
    () => units.find((u) => u.unitId === activeUnitId) ?? units[0],
    [activeUnitId, units],
  );

  const inCatalog = !embeddedTablet && ['catalog', 'records'].includes(activeUnitId);
  const [navigation, setNavigation] = useState(0);
  const [student, setStudent] = useState<string | null>(null);
  useEffect(() => {
    if (!embeddedTablet) return watchAccountChange(() => setStudent(null));
  }, []);
  const handleSelectUnit = (unitId: string) => {
    setActiveUnitId(unitId);
    setNavigation((n) => n + 1);
    const nextUrl = unitId === 'catalog' ? '/' : `/?unit=${encodeURIComponent(unitId)}`;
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
      <CourseNavigation
        units={units}
        current={inCatalog ? undefined : activeUnit}
        section={activeUnitId}
        catalogAvailable={!embeddedTablet}
        usingModel={llmEnabled}
        select={handleSelectUnit}
        student={student}
        logout={() => window.dispatchEvent(new Event('classroom.logout'))}
        openSettings={() => setIsModelModalOpen(true)}
      />

      {unitsBannerMessage && (
        <div
          role="alert"
          data-testid="backend-disconnect-banner"
          className="z-30 flex shrink-0 flex-wrap items-center justify-between gap-2.5 border-b border-amber-200/90 bg-amber-50 px-4 py-2.5 text-xs text-amber-950 sm:px-6"
        >
          <p className="min-w-0 flex-1 leading-relaxed break-words">{unitsBannerMessage}</p>
          <button
            type="button"
            disabled={isReconnectingUnits}
            onClick={() => void loadUnits(true)}
            className="inline-flex min-h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-amber-300 bg-white px-4 py-2 text-xs font-semibold text-amber-950 shadow-2xs transition hover:bg-amber-100/70 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isReconnectingUnits ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>正在连接…</span>
              </>
            ) : (
              <span>重新连接</span>
            )}
          </button>
        </div>
      )}

      <ApiSettingsModal
        isOpen={isModelModalOpen}
        onClose={() => setIsModelModalOpen(false)}
        moduleType={
          !inCatalog && isRegisteredModuleType(activeUnit.moduleType) ? activeUnit.moduleType : undefined
        }
        onConfigSaved={(_, nextEnabled) => setLlmEnabled(nextEnabled)}
      />

      {/* Active Course Module Canvas */}
      <div className="course-module-canvas min-h-0 flex-1 overflow-y-auto bg-[#f6f6fc]">
        {inCatalog ? (
          <Suspense fallback={<p className="p-8 text-center text-slate-600">正在加载课程目录…</p>}>
            <Classroom
              key={navigation}
              onSelect={handleSelectUnit}
              records={activeUnitId === 'records'}
              usingModel={llmEnabled}
              units={units}
              student={student}
              setStudent={setStudent}
            />
          </Suspense>
        ) : ActiveModule ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center gap-2 bg-[#f6f6fc] text-xs text-[#5b617c]">
                <Loader2 className="h-4 w-4 animate-spin text-[#5146cb]" />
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
          <div className="flex h-full items-center justify-center bg-[#f6f6fc] p-6 text-xs text-[#5b617c]">
            未注册的课型模板：<code>{activeUnit.moduleType}</code>，请在{' '}
            <code>frontend/src/modules/registry.ts</code> 中添加映射。
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
