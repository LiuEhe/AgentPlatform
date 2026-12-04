import type { InjectionKey, Ref } from 'vue'

export const adminEntryKey: InjectionKey<Readonly<Ref<string | undefined>>> = Symbol('admin-entry')
