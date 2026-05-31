import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';

const API_URL = Constants.expoConfig?.extra?.apiUrl || 'http://10.0.2.2:5000/api';

async function getToken() {
  return await AsyncStorage.getItem('@token');
}

async function request(endpoint, options = {}) {
  const token = await getToken();
  const headers = {
    'Content-Type': 'application/json',
    ...options.headers,
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_URL}${endpoint}`, {
    ...options,
    headers,
  });

  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.erro || 'Erro de conexão');
  }
  return data;
}

export const api = {
  // Auth
  login: (email, senha) =>
    request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, senha }),
    }),

  cadastrar: (dados) =>
    request('/auth/cadastrar', {
      method: 'POST',
      body: JSON.stringify(dados),
    }),

  // User
  me: () => request('/me'),

  // Treinos (aluno)
  treinoAtivo: () => request('/treinos/ativo'),
  treinoPendente: () => request('/treinos/pendente'),
  treinosHistorico: () => request('/treinos/historico'),
  iniciarTreino: (tipo_treino, cargas) =>
    request('/treinos/iniciar', {
      method: 'POST',
      body: JSON.stringify({ tipo_treino, cargas }),
    }),

  // Histórico
  historicoTreino: (treinoFiltro) =>
    request(`/historico_treino?treino_filtro=${encodeURIComponent(treinoFiltro)}`),

  // Progresso
  progresso: () => request('/progresso'),
  salvarProgresso: (dados) =>
    request('/progresso/salvar', {
      method: 'POST',
      body: JSON.stringify(dados),
    }),

  // Agenda aluno
  alunoAgenda: () => request('/aluno/agenda'),
  fazerCheckin: (agenda_id) =>
    request('/aluno/agenda/checkin', {
      method: 'POST',
      body: JSON.stringify({ agenda_id }),
    }),
  cancelarCheckin: (checkin_id) =>
    request(`/aluno/agenda/cancelar/${checkin_id}`, { method: 'DELETE' }),

  // Personal
  personalAlunos: () => request('/personal/alunos'),
  personalVerTreino: (email) => request(`/personal/aluno/${email}/treinos`),
  personalCriarTreino: (email, dados) =>
    request(`/personal/aluno/${email}/criar_treino`, {
      method: 'POST',
      body: JSON.stringify(dados),
    }),
  personalAprovarTreino: (email, id, dados) =>
    request(`/personal/aluno/${email}/aprovar_treino/${id}`, {
      method: 'POST',
      body: JSON.stringify(dados),
    }),
  personalRecusarTreino: (email, id) =>
    request(`/personal/aluno/${email}/recusar_treino/${id}`, { method: 'POST' }),
  personalAlunoProgresso: (email) => request(`/personal/aluno/${email}/progresso`),
  personalSalvarProgresso: (email, dados) =>
    request(`/personal/aluno/${email}/progresso/salvar`, {
      method: 'POST',
      body: JSON.stringify(dados),
    }),
  personalAlunoHistorico: (email) => request(`/personal/aluno/${email}/historico`),
  personalAlterarSenha: (email, nova_senha) =>
    request(`/personal/aluno/${email}/alterar_senha`, {
      method: 'POST',
      body: JSON.stringify({ nova_senha }),
    }),
  personalDesvincular: (email) =>
    request(`/personal/aluno/${email}/desvincular`, { method: 'POST' }),

  // Agenda personal
  personalAgenda: () => request('/personal/agenda'),
  personalCriarAgenda: (data, horario, vagas) =>
    request('/personal/agenda', {
      method: 'POST',
      body: JSON.stringify({ data, horario, vagas }),
    }),
  personalDeletarAgenda: (id) =>
    request(`/personal/agenda/${id}`, { method: 'DELETE' }),
  personalChamada: (checkin_id, status) =>
    request(`/personal/agenda/chamada/${checkin_id}/${status}`, { method: 'POST' }),

  // Chat
  mensagens: (email) => request(`/mensagens/${email}`),
  enviarMensagem: (destinatario, mensagem) =>
    request('/mensagens/enviar', {
      method: 'POST',
      body: JSON.stringify({ destinatario, mensagem }),
    }),
  naoLidas: () => request('/nao_lidas'),

  // Admin
  adminPersonais: () => request('/admin/personais'),
  adminVincularAluno: (email_aluno, email_personal) =>
    request('/admin/vincular_aluno', {
      method: 'POST',
      body: JSON.stringify({ email_aluno, email_personal }),
    }),
};

export default api;
