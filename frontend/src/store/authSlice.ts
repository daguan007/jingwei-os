import { createSlice, PayloadAction } from '@reduxjs/toolkit'

/** 身份只保存在内存；令牌由 HttpOnly Cookie 承载，JS 不接触。 */
interface AuthState {
  authenticated: boolean
  role: string | null
  username: string | null
  feedbackSubmitOnly: boolean
}

const initialState: AuthState = {
  authenticated: false,
  role: null,
  username: null,
  feedbackSubmitOnly: false,
}

const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    setIdentity(
      state,
      action: PayloadAction<{ role: string; username: string; feedback_submit_only?: boolean }>,
    ) {
      state.authenticated = true
      state.role = action.payload.role
      state.username = action.payload.username
      state.feedbackSubmitOnly = Boolean(action.payload.feedback_submit_only)
    },
    clearAuth(state) {
      state.authenticated = false
      state.role = null
      state.username = null
      state.feedbackSubmitOnly = false
    },
  },
})

export const { setIdentity, clearAuth } = authSlice.actions
export default authSlice.reducer
