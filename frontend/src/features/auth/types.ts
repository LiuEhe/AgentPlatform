import type { Ref } from 'vue'

export interface UserView {
  user_id: string
  username: string
  display_name: string
  status: 'active' | 'disabled'
  must_change_password: boolean
  has_avatar: boolean
  created_at: string
  updated_at: string
}
export type Gender = 'male' | 'female' | 'other' | 'undisclosed'
export interface UserProfile extends UserView {
  email: string | null
  gender: Gender | null
  birthday: string | null
  phone_number: string | null
  address: string | null
  bio: string | null
}
export type ProfilePatch = Partial<Pick<UserProfile, 'display_name' | 'email' | 'gender' | 'birthday' | 'phone_number' | 'address' | 'bio'>>
export interface AuthView { user: UserView; permissions: string[]; auth_session_id: string; csrf_token: string; expires_at: string }
export interface LoginInput { username: string; password: string }
export interface RegisterInput extends LoginInput { display_name: string }
export interface AuthTicket { epoch: number; userId: string; authSessionId: string; csrfToken: string; accessVersion?: number }
export type AuthInvalidation = 'logout' | 'expired' | 'password-required' | 'context-changed'
export type AuthPhase = 'unknown' | 'checking' | 'authenticated' | 'password-required' | 'anonymous' | 'logout-pending' | 'unconfirmed'
export interface AuthApi {
  register(input: RegisterInput): Promise<UserView>
  login(input: LoginInput): Promise<AuthView>
  me(): Promise<AuthView>
  logout(ticket: AuthTicket): Promise<void>
}
export interface AuthController {
  phase: Readonly<Ref<AuthPhase>>
  user: Readonly<Ref<UserView | null>>
  permissions: Readonly<Ref<readonly string[]>>
  epoch: Readonly<Ref<number>>
  storageAvailable: Readonly<Ref<boolean>>
  bootstrap(): Promise<void>
  revalidate(): Promise<void>
  login(input: LoginInput): Promise<void>
  logout(): Promise<void>
  invalidate(reason: AuthInvalidation): void
  capture(): AuthTicket | null
  captureAdmin(): AuthTicket | null
  isCurrent(ticket: AuthTicket): boolean
  registerCleanup(fn: () => void): () => void
  dispose(): void
}
