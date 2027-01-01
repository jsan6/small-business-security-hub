// Ready answers for a client's security questions (backend/app/questionnaire.py). For owners of a business.
import type { Questionnaire } from '../utils/questionnaire'
import { api } from './api'

export const getQuestionnaire = () => api.get<Questionnaire>('/questionnaire').then((answer) => answer.data)
