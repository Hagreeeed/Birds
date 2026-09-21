import { StatusBar } from 'expo-status-bar';
import { Feather } from '@expo/vector-icons';
import * as ImagePicker from 'expo-image-picker';
import * as SecureStore from 'expo-secure-store';
import React, { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Animated, Easing, Image, Keyboard, KeyboardAvoidingView, LayoutAnimation, Modal, Platform, Pressable, SafeAreaView, ScrollView, StyleSheet, Text, TextInput, TextInputProps, View } from 'react-native';
import { api, HistoryItem, loadTokens, ProfileData, Recognition, Species, SpeciesSummary, storeTokens, Tokens } from './src/api';

type Tab = 'recognize' | 'search' | 'history' | 'profile';
type Session = { email: string | null; nickname: string | null };

const FREE_LIMIT = 5;
const FREE_COUNT_KEY = 'birds-free-recognition-count';
const logo = require('./assets/logo.png');
const label = (bird?: Species | SpeciesSummary | null) => bird?.commonNameUa || bird?.commonName || bird?.latinName || 'Невідомий вид';
const latin = (bird?: Species | SpeciesSummary | null) => bird?.latinName || '';

const formatDate = (value: string) => new Date(value).toLocaleString('uk-UA', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });

function uniqueText(value: string | undefined, seen: Set<string>): string | undefined {
  if (!value?.trim()) return undefined;
  const parts = value.split(/(?<=[.!?])\s+|\n+/).map(part => part.trim()).filter(Boolean);
  const unique = parts.filter(part => {
    const normalized = part.toLocaleLowerCase('uk-UA').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    if (!normalized || seen.has(normalized)) return false;
    seen.add(normalized);
    return true;
  });
  return unique.length ? unique.join(' ') : undefined;
}


export default function App() {
  const [tab, setTab] = useState<Tab>('recognize');
  const [authorized, setAuthorized] = useState(false);
  const [session, setSession] = useState<Session>({ email: null, nickname: null });
  const [detail, setDetail] = useState<Species>();
  const [keyboardOpen, setKeyboardOpen] = useState(false);
  const screenAnim = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    loadTokens().then(stored => {
      setAuthorized(Boolean(stored.accessToken));
      setSession({ email: stored.email, nickname: stored.nickname });
    });
  }, []);

  useEffect(() => {
    const show = Keyboard.addListener('keyboardDidShow', () => setKeyboardOpen(true));
    const hide = Keyboard.addListener('keyboardDidHide', () => setKeyboardOpen(false));
    return () => { show.remove(); hide.remove(); };
  }, []);

  useEffect(() => {
    screenAnim.setValue(0);
    Animated.timing(screenAnim, { toValue: 1, duration: 220, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [tab, detail, screenAnim]);

  function applySession(tokens: Tokens) {
    setAuthorized(true);
    setSession({ email: tokens.email, nickname: tokens.nickname ?? null });
  }

  function openBird(bird: Species) {
    setDetail(bird);
    if (authorized) api.viewSpecies(bird.id).catch(() => undefined);
  }

  const screen = detail
    ? <SpeciesView bird={detail} close={() => setDetail(undefined)} />
    : tab === 'recognize'
      ? <Recognize authorized={authorized} open={openBird} goProfile={() => setTab('profile')} />
      : tab === 'search'
        ? <Search open={openBird} />
        : tab === 'history'
          ? <History authorized={authorized} open={openBird} goProfile={() => setTab('profile')} />
          : <Profile authorized={authorized} session={session} setSession={applySession} updateSession={nickname => setSession(current => ({ ...current, nickname }))} logout={() => api.logout().then(() => { setAuthorized(false); setSession({ email: null, nickname: null }); })} />;

  return <SafeAreaView style={styles.shell}>
    <StatusBar style="dark" />
    {!detail && <View style={styles.header}>
      <Image source={logo} style={styles.logo} />
      <Text style={styles.brand}>Ptashka</Text>
    </View>}
    <KeyboardAvoidingView style={styles.body} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Animated.View style={[styles.body, { opacity: screenAnim, transform: [{ translateY: screenAnim.interpolate({ inputRange: [0, 1], outputRange: [8, 0] }) }] }]}>
        {screen}
      </Animated.View>
    </KeyboardAvoidingView>
    {!detail && !keyboardOpen && <View style={styles.tabs}>{([
      ['recognize', 'camera', 'Фото'],
      ['search', 'search', 'Пошук'],
      ['history', 'clock', 'Історія'],
      ['profile', 'user', 'Профіль']
    ] as const).map(([key, icon, title]) => {
      const active = tab === key;
      return <Pressable key={key} style={[styles.tab, active && styles.tabOn]} onPress={() => setTab(key)}>
        <Feather name={icon} size={24} color={active ? '#2563EB' : '#64748B'} />
        <Text style={[styles.tabText, active && styles.tabTextOn]}>{title}</Text>
      </Pressable>;
    })}</View>}
  </SafeAreaView>;
}

function Recognize({ authorized, open, goProfile }: { authorized: boolean; open: (bird: Species) => void; goProfile: () => void }) {
  const [photo, setPhoto] = useState<ImagePicker.ImagePickerAsset>();
  const [result, setResult] = useState<Recognition>();
  const [busy, setBusy] = useState(false);
  const [freeCount, setFreeCount] = useState(0);
  const [limitOpen, setLimitOpen] = useState(false);

  useEffect(() => { SecureStore.getItemAsync(FREE_COUNT_KEY).then(value => setFreeCount(Number(value ?? 0) || 0)); }, []);

  async function pick(camera: boolean) {
    const permission = camera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) return Alert.alert('Потрібен доступ', 'Надайте доступ до фото або камери.');
    const response = camera ? await ImagePicker.launchCameraAsync({ quality: .85 }) : await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: .85 });
    if (!response.canceled) { setPhoto(response.assets[0]); setResult(undefined); }
  }

  async function incrementFreeCount() {
    if (authorized) return;
    const next = Math.min(FREE_LIMIT, freeCount + 1);
    setFreeCount(next);
    await SecureStore.setItemAsync(FREE_COUNT_KEY, String(next));
  }

  async function run() {
    if (!photo || busy) return;
    if (!authorized && freeCount >= FREE_LIMIT) { setLimitOpen(true); return; }
    setBusy(true);
    try { setResult(await api.recognize(photo)); await incrementFreeCount(); }
    catch (error) { Alert.alert('Помилка розпізнавання', String(error)); }
    finally { setBusy(false); }
  }

  return <ScrollView contentContainerStyle={styles.recognizePage}>
    {!photo ? <View style={styles.startBox}>
      <View style={styles.cameraBlock}>
        <Pressable style={styles.cameraCircle} onPress={() => pick(true)}><Feather name="camera" size={56} color="#fff" /></Pressable>
        <View style={styles.centerText}>
          <Text style={styles.recognizeTitle}>Розпізнати птаха</Text>
          <Text style={styles.recognizeSub}>Зробіть фото або виберіть з галереї</Text>
          {!authorized && <View style={styles.counterPill}><Text style={styles.counterMuted}>Залишилось спроб:</Text><Text style={styles.counterValue}>{Math.max(0, FREE_LIMIT - freeCount)}</Text></View>}
        </View>
      </View>
      <Pressable style={styles.galleryButton} onPress={() => pick(false)}><Feather name="image" size={24} color="#2563EB" /><Text style={styles.galleryText}>Вибрати з галереї</Text></Pressable>
    </View> : <View style={styles.selectedBox}>
      <View style={styles.previewWrap}><Image source={{ uri: photo.uri }} style={styles.preview} /><Pressable style={styles.closePhoto} onPress={() => { setPhoto(undefined); setResult(undefined); }}><Text style={styles.closePhotoText}>×</Text></Pressable></View>
      {!result && !busy && <Pressable style={styles.primaryBig} onPress={run}><Text style={styles.primaryBigText}>Розпізнати</Text></Pressable>}
      {busy && <View style={styles.loadingRow}><ActivityIndicator color="#2563EB" /><Text style={styles.loadingText}>Аналізую...</Text></View>}
    </View>}
    {result && <Result result={result} open={open} />}
    <LimitModal visible={limitOpen} close={() => setLimitOpen(false)} goProfile={() => { setLimitOpen(false); goProfile(); }} />
  </ScrollView>;
}

function LimitModal({ visible, close, goProfile }: { visible: boolean; close: () => void; goProfile: () => void }) {
  return <Modal transparent visible={visible} animationType="fade" onRequestClose={close}>
    <View style={styles.modalScrim}><View style={styles.limitCard}>
      <Pressable style={styles.modalClose} onPress={close}><Feather name="x" size={20} color="#1A2332" /></Pressable>
      <View style={styles.modalContent}>
        <View style={styles.modalIcon}><Feather name="alert-circle" size={32} color="#2563EB" /></View>
        <Text style={styles.modalTitle}>Ліміт вичерпано</Text>
        <Text style={styles.modalCopy}>Ви використали всі 5 безкоштовних розпізнавань. Увійдіть або створіть акаунт для продовження.</Text>
        <Pressable style={styles.modalPrimary} onPress={goProfile}><Text style={styles.modalPrimaryText}>Увійти</Text></Pressable>
        <Pressable style={styles.modalSecondary} onPress={close}><Text style={styles.modalSecondaryText}>Скасувати</Text></Pressable>
      </View>
    </View></View>
  </Modal>;
}

function Result({ result, open }: { result: Recognition; open: (bird: Species) => void }) {
  const uncertain = result.decision.status === 'uncertain';
  const mainConfidence = typeof result.confidence === 'number' ? Math.round(result.confidence * 100) : undefined;

  async function choose(bird: Species) {
    if (result.historyId) {
      try { await api.select(result.historyId, bird.id); } catch (error) { Alert.alert('Вибір не збережено', String(error)); }
    }
    open(bird);
  }

  return <View style={styles.resultBox}>
    <View style={styles.statusCenter}>{uncertain ? <View style={styles.statusWarn}><Feather name="alert-circle" size={20} color="#fff" /><Text style={styles.statusText}>Потрібен вибір</Text></View> : <View style={styles.statusOk}><Text style={styles.statusText}>✓ Впевнено</Text></View>}</View>
    {result.winner && <Pressable style={styles.mainResultCard} onPress={() => open(result.winner!)}>
      {result.winner.photos?.[0] && <Image source={{ uri: result.winner.photos[0] }} style={styles.mainResultImage} />}
      <View style={styles.mainResultInfo}><View style={styles.flex}><Text style={styles.mainResultName}>{label(result.winner)}</Text><Text style={styles.mainResultLatin}>{latin(result.winner)}</Text></View>{mainConfidence !== undefined && <Text style={styles.percentBig}>{mainConfidence}%</Text>}</View>
    </Pressable>}
    {result.alternatives.length > 0 && <View style={styles.altList}><Text style={styles.altTitle}>Інші варіанти</Text>{result.alternatives.map(bird => <BirdRow key={bird.id} bird={bird} onPress={() => uncertain ? choose(bird) : open(bird)} />)}</View>}
  </View>;
}

function Search({ open, seed }: { open: (bird: Species) => void; seed?: { query: string; key: number } }) {
  const [q, setQ] = useState(seed?.query ?? '');
  const [rows, setRows] = useState<SpeciesSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const requestId = useRef(0);

  useEffect(() => { if (seed) setQ(seed.query); }, [seed?.key]);
  useEffect(() => {
    const clean = q.trim();
    if (clean.length < 2) { setRows([]); setBusy(false); return; }
    const current = ++requestId.current;
    setBusy(true);
    const timer = setTimeout(() => {
      api.search(clean).then(result => {
        if (current === requestId.current) { LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut); setRows(result); }
      }).catch(error => Alert.alert('Помилка пошуку', String(error)))
        .finally(() => { if (current === requestId.current) setBusy(false); });
    }, 450);
    return () => clearTimeout(timer);
  }, [q]);

  async function load(row: SpeciesSummary) { try { Keyboard.dismiss(); open(await api.species(row.id)); } catch (error) { Alert.alert('Вид недоступний', String(error)); } }
  const showEmpty = q.trim().length >= 2 && rows.length === 0 && !busy;

  return <ScrollView contentContainerStyle={styles.searchPage} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" automaticallyAdjustKeyboardInsets>
    <View style={styles.searchWrap}><Feather name="search" size={20} color="#64748B" style={styles.searchIcon} /><TextInput value={q} onChangeText={setQ} returnKeyType="search" onSubmitEditing={() => Keyboard.dismiss()} placeholder="Синиця, Corvus, Kingfisher..." placeholderTextColor="#64748B" style={styles.searchInput} /></View>
    {busy && <ActivityIndicator color="#2563EB" />}
    {showEmpty ? <View style={styles.searchEmpty}><View style={styles.emptyIcon}><Feather name="search" size={32} color="#64748B" /></View><Text style={styles.emptyTitle}>Нічого не знайдено</Text><Text style={styles.emptySub}>Спробуйте інший запит</Text></View> : <View style={styles.grid}>{rows.map(row => <BirdTile key={row.id} bird={row} onPress={() => load(row)} />)}</View>}
  </ScrollView>;
}

function History({ authorized, open, goProfile }: { authorized: boolean; open: (bird: Species) => void; goProfile: () => void }) {
  const [rows, setRows] = useState<HistoryItem[]>([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!authorized) return; setBusy(true); api.history().then(setRows).catch(error => Alert.alert('Історія недоступна', String(error))).finally(() => setBusy(false)); }, [authorized]);

  function clear() {
    Alert.alert('Очистити історію?', 'Перегляди та розпізнавання буде видалено безповоротно.', [
      { text: 'Скасувати', style: 'cancel' },
      { text: 'Очистити', style: 'destructive', onPress: async () => {
        try { await api.clearHistory(); LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut); setRows([]); }
        catch (error) { Alert.alert('Не вдалося очистити', String(error)); }
      } },
    ]);
  }

  if (!authorized) return <View style={styles.historyGuest}><View style={styles.historyGuestIcon}><Feather name="clock" size={40} color="#2563EB" /></View><Text style={styles.historyGuestTitle}>Увійдіть, щоб переглянути історію</Text><Text style={styles.historyGuestCopy}>Зберігайте переглянуті види та розпізнавання для швидкого доступу</Text><Pressable style={styles.loginButton} onPress={goProfile}><Text style={styles.loginButtonText}>Увійти</Text></Pressable></View>;

  return <ScrollView contentContainerStyle={styles.historyPage}>
    {rows.length > 0 && <View style={styles.historyHeader}><Text style={styles.historyTitle}>Переглянуті птахи</Text><Pressable onPress={clear}><Text style={styles.clearHistory}>Очистити</Text></Pressable></View>}
    {busy && <ActivityIndicator color="#2563EB" />}
    {rows.length === 0 && !busy ? <View style={styles.searchEmpty}><View style={styles.emptyIcon}><Feather name="clock" size={32} color="#64748B" /></View><Text style={styles.emptyTitle}>Історія порожня</Text><Text style={styles.emptySub}>Відкриті картки птахів зʼявляться тут</Text></View> : rows.map(row => {
      const bird = row.type === 'viewed' ? row.species : row.selected || row.winner;
      if (!bird) return null;
      return <Pressable key={`${row.type}-${row.id}`} style={({ pressed }) => [styles.historyRow, pressed && styles.pressed]} onPress={() => open(bird)}>
        {row.type === 'recognition' && row.thumbnailBase64 ? <Image source={{ uri: `data:image/jpeg;base64,${row.thumbnailBase64}` }} style={styles.historyThumb} /> : bird.photos?.[0] ? <Image source={{ uri: bird.photos[0] }} style={styles.historyThumb} /> : <View style={styles.historyThumbFallback}><Feather name={row.type === 'viewed' ? 'eye' : 'camera'} size={28} color="#2563EB" /></View>}
        <View style={styles.flex}><Text style={styles.rowName}>{label(bird)}</Text><Text style={styles.rowLatin}>{latin(bird)}</Text><Text style={styles.historyMeta}>{row.type === 'viewed' ? 'Переглянуто' : typeof row.confidence === 'number' ? `${Math.round(row.confidence * 100)}%` : row.decisionStatus}</Text><Text style={styles.historyDate}>{formatDate(row.createdAt)}</Text></View><Feather name="chevron-right" size={20} color="#94A3B8" />
      </Pressable>;
    })}
  </ScrollView>;
}

function Profile({ authorized, session, setSession, updateSession, logout }: { authorized: boolean; session: Session; setSession: (tokens: Tokens) => void; updateSession: (nickname: string) => void; logout: () => void }) {
  const [registering, setRegistering] = useState(false);
  const [email, setEmail] = useState('');
  const [nickname, setNickname] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [profile, setProfile] = useState<ProfileData>();
  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState('');

  useEffect(() => {
    if (!authorized) { setProfile(undefined); return; }
    setBusy(true);
    api.profile().then(value => { setProfile(value); setEditName(value.nickname ?? ''); })
      .catch(error => Alert.alert('Профіль недоступний', String(error))).finally(() => setBusy(false));
  }, [authorized]);

  async function auth() {
    const cleanEmail = email.trim();
    const cleanNickname = nickname.trim();
    if (!cleanEmail || password.length < 8 || (registering && cleanNickname.length < 2)) return Alert.alert('Перевірте поля', 'Заповніть email, пароль від 8 символів і нікнейм для реєстрації.');
    setBusy(true);
    try {
      const tokens = registering ? await api.register(cleanEmail, password, cleanNickname) : await api.login(cleanEmail, password);
      await storeTokens(tokens); await SecureStore.deleteItemAsync(FREE_COUNT_KEY); setSession(tokens);
    } catch (error) { Alert.alert('Авторизація не вдалася', String(error)); }
    finally { setBusy(false); }
  }

  async function saveName() {
    const clean = editName.trim();
    if (clean.length < 2) return Alert.alert('Короткий нікнейм', 'Введіть щонайменше 2 символи.');
    setBusy(true);
    try { const updated = await api.updateProfile(clean); setProfile(updated); updateSession(updated.nickname ?? clean); setEditing(false); Keyboard.dismiss(); }
    catch (error) { Alert.alert('Не вдалося оновити профіль', String(error)); }
    finally { setBusy(false); }
  }

  if (authorized) return <ScrollView contentContainerStyle={styles.profilePage} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
    <View style={styles.profileCard}><View style={styles.profileAccent} /><View style={styles.profileTop}><View style={styles.profileAvatar}><Text style={styles.avatarLetter}>{(profile?.nickname || session.nickname || session.email || 'К')[0].toUpperCase()}</Text></View><View style={styles.flex}><Text style={styles.profileName}>{profile?.nickname || session.nickname || session.email?.split('@')[0] || 'Користувач'}</Text><Text style={styles.profileMail}>{profile?.email || session.email}</Text>{profile?.createdAt && <Text style={styles.memberSince}>З нами з {new Date(profile.createdAt).toLocaleDateString('uk-UA')}</Text>}</View></View><View style={styles.stats}><Stat number={String(profile?.recognitionCount ?? '—')} label="Розпізнань" /><Stat number={String(profile?.speciesCount ?? '—')} label="Видів" /><Stat number={String(profile?.activeDays ?? '—')} label="Днів" /></View></View>
    {busy && !profile && <ActivityIndicator color="#2563EB" />}
    <Text style={styles.settingsTitle}>Профіль</Text>
    {editing ? <View style={styles.editCard}><Field icon="user" label="Нікнейм" value={editName} onChangeText={setEditName} autoFocus returnKeyType="done" onSubmitEditing={saveName} /><View style={styles.editActions}><Pressable style={styles.cancelButton} onPress={() => { setEditing(false); Keyboard.dismiss(); }}><Text style={styles.cancelText}>Скасувати</Text></Pressable><Pressable style={styles.saveButton} onPress={saveName} disabled={busy}><Text style={styles.saveText}>Зберегти</Text></Pressable></View></View>
      : <Pressable style={styles.settingsRow} onPress={() => setEditing(true)}><View style={[styles.settingsIcon, { backgroundColor: '#2563EB18' }]}><Feather name="edit-2" size={20} color="#2563EB" /></View><View style={styles.flex}><Text style={styles.settingsText}>Редагувати нікнейм</Text><Text style={styles.settingsHint}>{profile?.nickname || 'Не вказано'}</Text></View><Feather name="chevron-right" size={20} color="#94A3B8" /></Pressable>}
    <View style={styles.settingsRow}><View style={[styles.settingsIcon, { backgroundColor: '#10B98118' }]}><Feather name="activity" size={20} color="#10B981" /></View><View style={styles.flex}><Text style={styles.settingsText}>Переглядів</Text><Text style={styles.settingsHint}>{profile?.viewCount ?? '—'}</Text></View></View>
    <Pressable style={styles.settingsRow} onPress={logout}><View style={[styles.settingsIcon, { backgroundColor: '#FEF2F2' }]}><Feather name="log-out" size={20} color="#EF4444" /></View><Text style={[styles.settingsText, { color: '#EF4444' }]}>Вийти</Text></Pressable>
  </ScrollView>;

  return <ScrollView contentContainerStyle={styles.authPage} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" automaticallyAdjustKeyboardInsets>
    <View style={styles.authIcon}><Feather name="user" size={48} color="#fff" /></View>
    <Text style={styles.authTitle}>{registering ? 'Створити акаунт' : 'Вітаємо!'}</Text><Text style={styles.authSub}>{registering ? 'Зберігайте історію розпізнавань' : 'Увійдіть до вашого акаунту'}</Text>
    <View style={styles.form}>{registering && <Field icon="user" label="Нікнейм" placeholder="Ваш нікнейм" value={nickname} onChangeText={setNickname} />}<Field icon="mail" label="Email" placeholder="example@mail.com" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" /><Field icon="lock" label="Пароль" placeholder="••••••••" value={password} onChangeText={setPassword} secureTextEntry returnKeyType="done" onSubmitEditing={auth} /><Pressable style={styles.submitButton} onPress={auth} disabled={busy}>{busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.submitText}>{registering ? 'Створити акаунт' : 'Увійти'}</Text>}</Pressable></View>
    <Pressable style={styles.authToggle} onPress={() => setRegistering(!registering)}><Text style={styles.authToggleText}>{registering ? 'Вже є акаунт? Увійти' : 'Немає акаунту? Створити'}</Text></Pressable>
  </ScrollView>;
}

function SpeciesView({ bird, close }: { bird: Species; close: () => void }) {
  const [imageIndex, setImageIndex] = useState(0);
  const fade = useRef(new Animated.Value(1)).current;
  const photos = bird.photos?.length ? bird.photos : bird.photoUrl ? [bird.photoUrl] : [];
  const seen = new Set<string>();
  const description = uniqueText(bird.descriptionUa, seen);
  const facts = uniqueText(bird.funFactsUa, seen);
  const habitat = uniqueText(bird.habitatUa, seen);

  function changeImage(next: number) {
    Animated.timing(fade, { toValue: 0, duration: 110, useNativeDriver: true }).start(() => {
      setImageIndex((next + photos.length) % photos.length);
      Animated.timing(fade, { toValue: 1, duration: 220, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
    });
  }

  return <ScrollView style={styles.detailShell} contentContainerStyle={styles.detailContent}>
    <View style={styles.detailImageWrap}>{photos[imageIndex] && <Animated.Image source={{ uri: photos[imageIndex] }} style={[styles.detailImage, { opacity: fade }]} />}<Pressable style={styles.detailBack} onPress={close}><Feather name="chevron-left" size={26} color="#1A2332" /></Pressable>{photos.length > 1 && <><Pressable style={[styles.carouselArrow, styles.carouselLeft]} onPress={() => changeImage(imageIndex - 1)}><Feather name="chevron-left" size={20} color="#1A2332" /></Pressable><Pressable style={[styles.carouselArrow, styles.carouselRight]} onPress={() => changeImage(imageIndex + 1)}><Feather name="chevron-right" size={20} color="#1A2332" /></Pressable><View style={styles.dots}>{photos.map((_, i) => <Pressable key={i} onPress={() => changeImage(i)} style={[styles.dot, i === imageIndex && styles.dotOn]} />)}</View></>}</View>
    <View style={styles.detailText}><Text style={styles.detailTitle}>{label(bird)}</Text><Text style={styles.detailLatin}>{bird.latinName}</Text><View style={styles.infoChips}>{[["Родина", bird.familyNameUa], ["Ряд", bird.orderNameUa], ["Міграція", bird.migratory === true ? 'перелітний' : bird.migratory === false ? 'осілий' : undefined], ["Статус", bird.conservationStatus]].filter(([, value]) => Boolean(value)).map(([key, value]) => <View key={String(key)} style={styles.infoChip}><Text style={styles.infoLabel}>{key}</Text><Text style={styles.infoValue}>{value}</Text></View>)}</View>{description && <Section title="Опис"><Text style={styles.sectionText}>{description}</Text></Section>}{facts && <Section title="Цікаві факти"><Text style={styles.sectionText}>{facts}</Text></Section>}{habitat && <Section title="Середовище"><Text style={styles.sectionText}>{habitat}</Text></Section>}</View>
  </ScrollView>;
}

function BirdRow({ bird, onPress }: { bird: Species | SpeciesSummary; onPress: () => void }) { const photo = 'photos' in bird ? bird.photos?.[0] : bird.photoUrl; return <Pressable style={styles.altRow} onPress={onPress}>{photo ? <Image source={{ uri: photo }} style={styles.altThumb} /> : <View style={styles.altThumbFallback}><Feather name="feather" size={26} color="#2563EB" /></View>}<View style={styles.flex}><Text style={styles.rowName} numberOfLines={1}>{label(bird)}</Text><Text style={styles.rowLatin} numberOfLines={1}>{latin(bird)}</Text></View></Pressable>; }
function BirdTile({ bird, onPress }: { bird: SpeciesSummary; onPress: () => void }) { return <Pressable style={({ pressed }) => [styles.tile, pressed && styles.pressed]} onPress={onPress}>{bird.photoUrl ? <Image source={{ uri: bird.photoUrl }} style={styles.tileImage} /> : <View style={styles.tileImageFallback}><Feather name="feather" size={34} color="#2563EB" /></View>}<View style={styles.tileText}><Text style={styles.tileName} numberOfLines={1}>{label(bird)}</Text><Text style={styles.tileLatin} numberOfLines={1}>{bird.latinName}</Text></View></Pressable>; }
type FieldProps = TextInputProps & { icon: keyof typeof Feather.glyphMap; label: string };
function Field({ icon, label: fieldLabel, ...inputProps }: FieldProps) {
  return <View>
    <Text style={styles.fieldLabel}>{fieldLabel}</Text>
    <View style={styles.fieldWrap}><Feather name={icon} size={20} color="#64748B" style={styles.fieldIcon} />
      <TextInput {...inputProps} style={styles.fieldInput} placeholderTextColor="#64748B" />
    </View>
  </View>;
}
function Stat({ number, label: text }: { number: string; label: string }) { return <View style={styles.stat}><Text style={styles.statNumber}>{number}</Text><Text style={styles.statLabel}>{text}</Text></View>; }
function SettingsRow({ icon, color, text }: { icon: keyof typeof Feather.glyphMap; color: string; text: string }) { return <View style={styles.settingsRow}><View style={[styles.settingsIcon, { backgroundColor: color + '18' }]}><Feather name={icon} size={20} color={color} /></View><Text style={styles.settingsText}>{text}</Text></View>; }
function Section({ title, children }: { title: string; children: React.ReactNode }) { return <View><Text style={styles.sectionTitle}>{title}</Text>{children}</View>; }

const styles = StyleSheet.create({
  shell: { flex: 1, backgroundColor: '#F8FAFB' },
  header: { backgroundColor: '#fff', borderBottomWidth: 1, borderBottomColor: '#E2E8F0', paddingHorizontal: 24, paddingVertical: 16, flexDirection: 'row', alignItems: 'center', gap: 12, shadowColor: '#000', shadowOpacity: .05, shadowRadius: 4, elevation: 2 },
  logo: { width: 56, height: 56, resizeMode: 'contain' },
  brand: { fontSize: 24, fontWeight: '800', color: '#2563EB' },
  body: { flex: 1 },
  tabs: { minHeight: 76, backgroundColor: '#fff', borderTopWidth: 1, borderTopColor: '#E2E8F0', flexDirection: 'row', alignItems: 'center', justifyContent: 'space-around', paddingHorizontal: 8, shadowColor: '#000', shadowOpacity: .12, shadowRadius: 10, elevation: 10 },
  tab: { alignItems: 'center', gap: 6, paddingVertical: 12, paddingHorizontal: 16, borderRadius: 12, minWidth: 78 },
  tabOn: { backgroundColor: '#EFF6FF' },
  tabText: { fontSize: 12, fontWeight: '600', color: '#64748B' },
  tabTextOn: { color: '#2563EB' },
  flex: { flex: 1 },
  recognizePage: { minHeight: '100%', paddingHorizontal: 24, paddingVertical: 32, alignItems: 'center', justifyContent: 'center', gap: 32 },
  startBox: { width: '100%', gap: 32 },
  cameraBlock: { alignItems: 'center', gap: 24 },
  cameraCircle: { width: 128, height: 128, borderRadius: 64, backgroundColor: '#2563EB', alignItems: 'center', justifyContent: 'center', shadowColor: '#2563EB', shadowOpacity: .25, shadowRadius: 14, elevation: 8 },
  centerText: { alignItems: 'center' },
  recognizeTitle: { fontSize: 20, fontWeight: '700', color: '#1A2332', marginBottom: 4 },
  recognizeSub: { fontSize: 14, color: '#64748B' },
  counterPill: { marginTop: 12, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, backgroundColor: '#EFF6FF', borderWidth: 1, borderColor: '#BFDBFE' },
  counterMuted: { color: '#64748B', fontSize: 12 },
  counterValue: { color: '#2563EB', fontWeight: '800', fontSize: 14 },
  galleryButton: { width: '100%', flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 12, paddingHorizontal: 24, paddingVertical: 16, borderRadius: 16, backgroundColor: '#fff', borderWidth: 2, borderColor: '#E2E8F0' },
  galleryText: { fontWeight: '700', color: '#1A2332' },
  selectedBox: { width: '100%', gap: 24 },
  previewWrap: { borderRadius: 24, overflow: 'hidden', shadowColor: '#000', shadowOpacity: .18, shadowRadius: 18, elevation: 8 },
  preview: { width: '100%', aspectRatio: 1, backgroundColor: '#E2E8F0' },
  closePhoto: { position: 'absolute', top: 16, right: 16, width: 40, height: 40, borderRadius: 20, backgroundColor: 'rgba(255,255,255,.9)', alignItems: 'center', justifyContent: 'center' },
  closePhotoText: { fontSize: 24, lineHeight: 28, color: '#1A2332' },
  primaryBig: { width: '100%', paddingVertical: 16, borderRadius: 16, backgroundColor: '#2563EB', alignItems: 'center', shadowColor: '#2563EB', shadowOpacity: .25, shadowRadius: 12, elevation: 6 },
  primaryBigText: { color: '#fff', fontSize: 18, fontWeight: '800' },
  loadingRow: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 12, paddingVertical: 16 },
  loadingText: { fontSize: 18, fontWeight: '700', color: '#1A2332' },
  resultBox: { width: '100%', gap: 24 },
  statusCenter: { alignItems: 'center' },
  statusOk: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 16, paddingVertical: 8, borderRadius: 999, backgroundColor: '#10B981' },
  statusWarn: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 16, paddingVertical: 8, borderRadius: 999, backgroundColor: '#F97316' },
  statusText: { color: '#fff', fontWeight: '800' },
  mainResultCard: { backgroundColor: '#fff', borderRadius: 24, overflow: 'hidden', borderWidth: 2, borderColor: '#2563EB', shadowColor: '#000', shadowOpacity: .12, shadowRadius: 10, elevation: 5 },
  mainResultImage: { width: '100%', height: 192, backgroundColor: '#E2E8F0' },
  mainResultInfo: { padding: 20, flexDirection: 'row', alignItems: 'center', gap: 12 },
  mainResultName: { fontSize: 18, fontWeight: '800', color: '#1A2332' },
  mainResultLatin: { fontSize: 14, color: '#64748B', fontStyle: 'italic' },
  percentBig: { fontSize: 30, fontWeight: '900', color: '#2563EB' },
  altList: { gap: 12 },
  altTitle: { fontSize: 14, fontWeight: '800', color: '#64748B', paddingHorizontal: 8 },
  altRow: { flexDirection: 'row', alignItems: 'center', gap: 16, backgroundColor: '#fff', borderRadius: 16, borderWidth: 1, borderColor: '#E2E8F0', padding: 16 },
  altThumb: { width: 80, height: 80, borderRadius: 12, backgroundColor: '#E2E8F0' },
  altThumbFallback: { width: 80, height: 80, borderRadius: 12, backgroundColor: '#F1F5F9', alignItems: 'center', justifyContent: 'center' },
  rowName: { fontWeight: '800', color: '#1A2332' },
  rowLatin: { color: '#64748B', fontStyle: 'italic', marginTop: 2 },
  modalScrim: { flex: 1, backgroundColor: 'rgba(0,0,0,.5)', alignItems: 'center', justifyContent: 'center', padding: 24 },
  limitCard: { width: '100%', borderRadius: 24, backgroundColor: '#fff', padding: 24, shadowColor: '#000', shadowOpacity: .25, shadowRadius: 20, elevation: 12 },
  modalClose: { position: 'absolute', top: 16, right: 16, width: 32, height: 32, borderRadius: 16, backgroundColor: '#F1F5F9', alignItems: 'center', justifyContent: 'center', zIndex: 2 },
  modalContent: { alignItems: 'center', paddingTop: 16 },
  modalIcon: { width: 64, height: 64, borderRadius: 32, backgroundColor: '#EFF6FF', alignItems: 'center', justifyContent: 'center', marginBottom: 16 },
  modalTitle: { fontSize: 20, fontWeight: '800', color: '#1A2332', marginBottom: 8 },
  modalCopy: { color: '#64748B', textAlign: 'center', marginBottom: 24, lineHeight: 20 },
  modalPrimary: { width: '100%', paddingVertical: 14, borderRadius: 16, backgroundColor: '#2563EB', alignItems: 'center', marginBottom: 12 },
  modalPrimaryText: { color: '#fff', fontWeight: '800' },
  modalSecondary: { width: '100%', paddingVertical: 12, borderRadius: 16, backgroundColor: '#F1F5F9', alignItems: 'center' },
  modalSecondaryText: { color: '#1A2332', fontWeight: '700' },
  searchPage: { minHeight: '100%', paddingHorizontal: 24, paddingTop: 24, paddingBottom: 24 },
  searchWrap: { position: 'relative', marginBottom: 24 },
  searchIcon: { position: 'absolute', left: 16, top: 15, zIndex: 1 },
  searchInput: { width: '100%', paddingLeft: 48, paddingRight: 16, paddingVertical: 14, borderRadius: 16, borderWidth: 2, borderColor: '#E2E8F0', backgroundColor: '#fff', color: '#1A2332' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 16 },
  tile: { width: '47.5%', backgroundColor: '#fff', borderRadius: 16, overflow: 'hidden', borderWidth: 1, borderColor: '#E2E8F0' },
  tileImage: { width: '100%', aspectRatio: 1, backgroundColor: '#E2E8F0' },
  tileImageFallback: { width: '100%', aspectRatio: 1, backgroundColor: '#F1F5F9', alignItems: 'center', justifyContent: 'center' },
  tileText: { padding: 12 },
  tileName: { fontSize: 14, fontWeight: '800', color: '#1A2332' },
  tileLatin: { fontSize: 12, color: '#64748B', fontStyle: 'italic', marginTop: 2 },
  searchEmpty: { alignItems: 'center', paddingVertical: 64 },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, backgroundColor: '#F1F5F9', alignItems: 'center', justifyContent: 'center', marginBottom: 16 },
  emptyTitle: { color: '#1A2332', fontWeight: '800' },
  emptySub: { color: '#64748B', fontSize: 14, marginTop: 4 },
  historyGuest: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 24 },
  historyGuestIcon: { width: 80, height: 80, borderRadius: 40, backgroundColor: '#EFF6FF', alignItems: 'center', justifyContent: 'center', marginBottom: 24 },
  historyGuestTitle: { fontSize: 20, fontWeight: '800', color: '#1A2332', textAlign: 'center', marginBottom: 8 },
  historyGuestCopy: { color: '#64748B', textAlign: 'center', lineHeight: 20, marginBottom: 32 },
  loginButton: { paddingHorizontal: 32, paddingVertical: 14, borderRadius: 16, backgroundColor: '#2563EB', shadowColor: '#2563EB', shadowOpacity: .25, shadowRadius: 12, elevation: 6 },
  loginButtonText: { color: '#fff', fontWeight: '800' },
  historyPage: { paddingHorizontal: 24, paddingVertical: 24, gap: 12 },
  historyRow: { flexDirection: 'row', alignItems: 'center', gap: 16, backgroundColor: '#fff', borderRadius: 16, borderWidth: 1, borderColor: '#E2E8F0', padding: 16 },
  historyThumb: { width: 80, height: 80, borderRadius: 12, backgroundColor: '#E2E8F0' },
  historyThumbFallback: { width: 80, height: 80, borderRadius: 12, backgroundColor: '#F1F5F9', alignItems: 'center', justifyContent: 'center' },
  historyMeta: { color: '#2563EB', fontWeight: '800', fontSize: 12, marginTop: 8 },
  profilePage: { paddingHorizontal: 24, paddingVertical: 24, gap: 12 },
  profileCard: { borderRadius: 24, backgroundColor: '#2563EB', padding: 24, marginBottom: 12, overflow: 'hidden', shadowColor: '#000', shadowOpacity: .16, shadowRadius: 12, elevation: 7 },
  profileAccent: { position: 'absolute', right: -50, top: -30, width: 170, height: 170, borderRadius: 85, backgroundColor: '#10B981', opacity: .75 },
  profileTop: { flexDirection: 'row', alignItems: 'center', gap: 16, marginBottom: 24 },
  profileAvatar: { width: 80, height: 80, borderRadius: 40, backgroundColor: 'rgba(255,255,255,.2)', borderWidth: 2, borderColor: 'rgba(255,255,255,.3)', alignItems: 'center', justifyContent: 'center' },
  profileName: { color: '#fff', fontSize: 20, fontWeight: '900' },
  profileMail: { color: 'rgba(255,255,255,.9)', fontSize: 14, marginTop: 2 },
  stats: { flexDirection: 'row', borderTopWidth: 1, borderTopColor: 'rgba(255,255,255,.2)', paddingTop: 16 },
  stat: { flex: 1, alignItems: 'center' },
  statNumber: { color: '#fff', fontSize: 30, fontWeight: '900' },
  statLabel: { color: 'rgba(255,255,255,.8)', fontSize: 12, marginTop: 4 },
  settingsTitle: { fontSize: 14, fontWeight: '800', color: '#64748B', paddingHorizontal: 8, marginBottom: 4 },
  settingsRow: { width: '100%', flexDirection: 'row', alignItems: 'center', gap: 16, paddingHorizontal: 20, paddingVertical: 16, backgroundColor: '#fff', borderRadius: 16, borderWidth: 1, borderColor: '#E2E8F0' },
  settingsIcon: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  settingsText: { color: '#1A2332', fontWeight: '700' },
  authPage: { minHeight: '100%', paddingHorizontal: 24, paddingVertical: 24, justifyContent: 'center' },
  authIcon: { width: 96, height: 96, borderRadius: 48, backgroundColor: '#2563EB', alignItems: 'center', justifyContent: 'center', alignSelf: 'center', marginBottom: 24, shadowColor: '#2563EB', shadowOpacity: .25, shadowRadius: 12, elevation: 6 },
  authTitle: { fontSize: 24, fontWeight: '900', color: '#1A2332', textAlign: 'center', marginBottom: 8 },
  authSub: { color: '#64748B', textAlign: 'center', marginBottom: 32 },
  form: { gap: 16 },
  fieldLabel: { fontSize: 14, fontWeight: '800', color: '#1A2332', marginBottom: 8 },
  fieldWrap: { position: 'relative' },
  fieldIcon: { position: 'absolute', left: 16, top: 15, zIndex: 1 },
  fieldInput: { width: '100%', paddingLeft: 48, paddingRight: 16, paddingVertical: 14, borderRadius: 16, borderWidth: 2, borderColor: '#E2E8F0', backgroundColor: '#fff', color: '#1A2332' },
  submitButton: { width: '100%', paddingVertical: 16, borderRadius: 16, backgroundColor: '#2563EB', alignItems: 'center', marginTop: 8, shadowColor: '#2563EB', shadowOpacity: .25, shadowRadius: 12, elevation: 6 },
  submitText: { color: '#fff', fontWeight: '800' },
  authToggle: { marginTop: 24, alignItems: 'center' },
  authToggleText: { color: '#2563EB', fontWeight: '700', fontSize: 14 },
  detailShell: { flex: 1, backgroundColor: '#F8FAFB' },
  detailContent: { paddingBottom: 24 },
  detailImageWrap: { position: 'relative', backgroundColor: '#000', width: '100%', aspectRatio: 4 / 3 },
  detailImage: { width: '100%', aspectRatio: 4 / 3, backgroundColor: '#111' },
  detailBack: { position: 'absolute', top: 16, left: 16, width: 46, height: 46, borderRadius: 23, backgroundColor: 'rgba(255,255,255,.9)', alignItems: 'center', justifyContent: 'center' },
  carouselArrow: { position: 'absolute', top: '48%', width: 38, height: 38, borderRadius: 19, backgroundColor: 'rgba(255,255,255,.9)', alignItems: 'center', justifyContent: 'center' },
  carouselLeft: { left: 16 },
  carouselRight: { right: 16 },
  dots: { position: 'absolute', bottom: 16, left: 0, right: 0, flexDirection: 'row', justifyContent: 'center', gap: 8 },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: 'rgba(255,255,255,.5)' },
  dotOn: { width: 32, backgroundColor: '#fff' },
  detailText: { paddingHorizontal: 24, paddingVertical: 24, gap: 24 },
  detailTitle: { fontSize: 24, fontWeight: '900', color: '#1A2332' },
  detailLatin: { fontSize: 18, color: '#64748B', fontStyle: 'italic', marginTop: 4 },
  infoChips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  infoChip: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 12, backgroundColor: '#EFF6FF', borderWidth: 1, borderColor: '#BFDBFE' },
  infoLabel: { fontSize: 12, color: '#64748B' },
  infoValue: { fontSize: 14, color: '#1A2332', fontWeight: '800', marginTop: 2 },
  sectionTitle: { fontSize: 18, fontWeight: '900', color: '#1A2332', marginBottom: 12 },
  historyHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 },
  historyTitle: { fontSize: 18, fontWeight: '900', color: '#1A2332' },
  clearHistory: { color: '#EF4444', fontWeight: '800', padding: 8 },
  historyDate: { color: '#94A3B8', fontSize: 11, marginTop: 5 },
  avatarLetter: { color: '#fff', fontSize: 32, fontWeight: '900' },
  memberSince: { color: 'rgba(255,255,255,.72)', fontSize: 11, marginTop: 5 },
  editCard: { gap: 16, padding: 18, borderRadius: 16, backgroundColor: '#fff', borderWidth: 1, borderColor: '#E2E8F0' },
  editActions: { flexDirection: 'row', gap: 12, justifyContent: 'flex-end' },
  cancelButton: { paddingHorizontal: 18, paddingVertical: 12, borderRadius: 12, backgroundColor: '#F1F5F9' },
  cancelText: { color: '#475569', fontWeight: '800' },
  saveButton: { paddingHorizontal: 18, paddingVertical: 12, borderRadius: 12, backgroundColor: '#2563EB' },
  saveText: { color: '#fff', fontWeight: '800' },
  settingsHint: { color: '#64748B', fontSize: 12, marginTop: 3 },
  pressed: { opacity: .72, transform: [{ scale: .985 }] },
  sectionText: { color: '#1A2332', lineHeight: 22 }
});
