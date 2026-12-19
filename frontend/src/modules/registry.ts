import type { ComponentType } from 'react';
import type { UnitSummary } from '../types/agentUi';

export interface CourseModuleProps {
  unit: UnitSummary;
  units: UnitSummary[];
  onSelectUnit: (unitId: string) => void;
}

type ModuleLoader = () => Promise<{ default: ComponentType<CourseModuleProps> }>;

/**
 * Course-type Module Registry.
 * Adding a new course template (e.g. reading, speaking_dialogue) only requires
 * creating a new folder under src/modules/<type>/ and registering 1 line here.
 */
export const MODULE_REGISTRY = {
  writing: () => import('./writing/WritingModule'),
  listening_speaking: () => import('./listening/ListeningModule'),
  speaking_dialogue: () => import('./speaking/SpeakingModule'),
  // Future course types (uncomment & add folder when ready):
  // reading: () => import('./reading/ReadingModule'),
} as const satisfies Record<string, ModuleLoader>;

export type ModuleType = keyof typeof MODULE_REGISTRY;

export function isRegisteredModuleType(value: string): value is ModuleType {
  return Object.prototype.hasOwnProperty.call(MODULE_REGISTRY, value);
}

export const MODULE_TYPE_LABELS: Record<string, string> = {
  writing: '写作课',
  listening_speaking: '听说教材',
  reading: '阅读课',
  speaking_dialogue: '情境口语',
};
