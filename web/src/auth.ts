import {
  browserSupportsWebAuthn,
  startAuthentication,
  startRegistration,
  type PublicKeyCredentialCreationOptionsJSON,
  type PublicKeyCredentialRequestOptionsJSON,
} from '@simplewebauthn/browser'
import { request } from './api'

export type PhoneMethod = 'flash_call' | 'call_check' | 'telegram'
export type Method = PhoneMethod | 'passkey'
export type Challenge = { challenge: string; number?: string; backup?: string | null }
export const supportsKeys = window.isSecureContext && browserSupportsWebAuthn()
const keys = 'auth/passkeys'

export const auth = {
  methods: () => request<{ methods: Method[]; bot_username?: string }>('auth/methods'),
  send: (phone: string, method: PhoneMethod) => request<Challenge>('auth/request', { phone, method }),
  verify: (challenge: string, code: string) => request('auth/verify', { challenge, code }),
  status: (challenge: string) =>
    request<{ status: 'pending' | 'confirmed' }>('auth/call-status', { challenge }),
  info: () =>
    request<{
      count: number
      recent: boolean
      offer: boolean
      keys: { id: string; label: string; suffix: string }[]
    }>(keys),
  reset: () => request(keys + '/reset', {}),
  revoke: (id: string) => request(keys + '/' + id + '/revoke', {}),
  dismiss: () => request(keys + '/dismiss', {}),
  async register(label: string) {
    const optionsJSON = await request<PublicKeyCredentialCreationOptionsJSON>(keys + '/register/options', {})
    const credential = await startRegistration({ optionsJSON })
    await request(keys + '/register', { challenge: optionsJSON.challenge, credential, label })
  },
  async login() {
    const optionsJSON = await request<PublicKeyCredentialRequestOptionsJSON>(keys + '/login/options', {})
    const credential = await startAuthentication({ optionsJSON })
    await request(keys + '/login', { challenge: optionsJSON.challenge, credential })
  },
}
