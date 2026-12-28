import { createContext, useContext } from 'react'
import { text, type Language } from './text'

export const LanguageContext = createContext<Language>('en')
export const useText = () => text[useContext(LanguageContext)]

/** Turns an error code into a sentence. */
export function useErrorText() {
  const { errors } = useText()
  return (code: string) => errors[code as keyof typeof errors] ?? errors.other
}
