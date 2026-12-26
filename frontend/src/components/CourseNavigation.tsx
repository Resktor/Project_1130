import {
  BookOpen,
  ChartNoAxesColumn,
  Headphones,
  LayoutGrid,
  LogOut,
  MessagesSquare,
  PenLine,
  SlidersHorizontal,
} from 'lucide-react';
import { MODULE_TYPE_LABELS } from '../modules/registry';
import type { UnitSummary } from '../types/agentUi';
import './course-navigation.css';

const icons: Record<string, typeof BookOpen> = {
  writing: PenLine,
  listening_speaking: Headphones,
  speaking_dialogue: MessagesSquare,
};

interface NavigationProps {
  units: UnitSummary[];
  current?: UnitSummary;
  section: string;
  catalogAvailable: boolean;
  usingModel: boolean;
  student: string | null;
  logout: () => void;
  select: (id: string) => void;
  openSettings: () => void;
}

export function CourseNavigation({
  units,
  current,
  section,
  catalogAvailable,
  usingModel,
  select,
  openSettings,
  student,
  logout,
}: NavigationProps) {
  const model =
    current?.moduleType === 'speaking_dialogue'
      ? '外部模型配置'
      : '模型配置 · ' + (usingModel ? '模型已启用' : '本地规则');

  return (
    <nav className="course-nav" data-testid="course-unit-switcher" aria-label="课程单元">
      <div className="course-nav-inner">
        <div className="course-wordmark">
          <svg width="37" height="35" viewBox="0 0 42 38" aria-hidden="true">
            <circle cx="21" cy="11" r="7.5" fill="#ffb76f" />
            <path d="M3 7c8 0 13 4 16 9v17a26 26 0 0 0-16-7Z" fill="#fffdf4" />
            <path d="M39 7c-8 0-13 4-16 9v17a26 26 0 0 1 16-7Z" fill="#a7a3ff" />
            <path
              d="M8 16l3 4 4-4m14 3 4-3"
              stroke="#312c71"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
              fill="none"
            />
          </svg>
          <span>悟空伴学</span>
        </div>
        {(current || student) && (
          <>
            <div className="course-tabs">
              {catalogAvailable && (
                <button
                  type="button"
                  data-testid="catalog-home"
                  aria-current={section === 'catalog' ? 'page' : undefined}
                  onClick={() => select('catalog')}
                >
                  <LayoutGrid size={17} />
                  我的书架
                </button>
              )}
              {!current && (
                <button
                  type="button"
                  data-testid="learning-records"
                  aria-current={section === 'records' ? 'page' : undefined}
                  onClick={() => select('records')}
                >
                  <ChartNoAxesColumn size={18} />
                  学习记录
                </button>
              )}
              {current &&
                units.map((unit) => {
                  const Icon = icons[unit.moduleType] ?? BookOpen;
                  const label = MODULE_TYPE_LABELS[unit.moduleType] ?? unit.moduleType;
                  return (
                    <button
                      type="button"
                      key={unit.unitId}
                      data-testid={'switch-unit-' + unit.unitId}
                      aria-current={unit.unitId === current.unitId ? 'page' : undefined}
                      aria-label={unit.code + ' · ' + label}
                      onClick={() => select(unit.unitId)}
                    >
                      <Icon size={17} aria-hidden="true" />
                      <span>{unit.code}</span>
                      {label}
                    </button>
                  );
                })}
            </div>
            <div className="course-utilities">
              <button
                className="course-settings"
                data-testid="global-model-config-btn"
                type="button"
                aria-label="模型配置"
                title={model}
                onClick={openSettings}
              >
                <SlidersHorizontal size={16} aria-hidden="true" />
                <span>{model}</span>
              </button>
              {!current && student && (
                <button
                  className="course-exit"
                  type="button"
                  title="退出登录"
                  aria-label="退出登录"
                  onClick={logout}
                >
                  <span>{student}</span>
                  <LogOut size={17} />
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </nav>
  );
}
