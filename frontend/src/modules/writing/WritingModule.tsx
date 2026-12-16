import Writing from '../../Writing';
import type { CourseModuleProps } from '../registry';

/**
 * Writing course module wrapper.
 * Keeps Writing.tsx completely untouched while participating in MODULE_REGISTRY.
 */
export default function WritingModule(_props: CourseModuleProps) {
  return <Writing />;
}
