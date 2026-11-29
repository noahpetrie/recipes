<template>
    <!-- home fork: talk to the scan panel (cookbook/views/home_voice.py). Audio goes straight to OpenAI over WebRTC;
         the model's tool calls run in Kitchen as the signed-in user and are applied right away, each with an Undo. -->
    <div v-if="state != 'off'" class="sv" :class="'sv-' + state" role="region" aria-label="Voice">
        <div class="sv-head">
            <span class="sv-dot" aria-hidden="true"></span>
            <span class="sv-status" aria-live="polite">{{ statusText }}</span>
            <v-spacer />
            <v-btn size="small" variant="text" prepend-icon="fa-solid fa-stop" @click="stop">Stop</v-btn>
        </div>
        <p v-if="!foodId && state == 'live' && !feed.length" class="sv-hint">Scan an item, then say things like “expires December 13”, “two in the fridge”
            or “split it into four bags and freeze them”.</p>
        <p v-else-if="state == 'live' && !feed.length" class="sv-hint">Tell me about {{ foodName }}: a best-before date, how many, where it goes…</p>
        <ul class="sv-feed">
            <li v-for="f in feed.slice(-6)" :key="f.id" :class="'sv-' + f.kind">
                <v-icon :icon="f.kind == 'heard' ? 'fa-solid fa-quote-left' : f.kind == 'done' ? 'fa-solid fa-circle-check' : f.kind == 'error' ? 'fa-solid fa-circle-exclamation' : 'fa-solid fa-rotate-left'" size="x-small" />
                <span class="flex-grow-1" :class="{'sv-undone': f.undone}">{{ f.text }}</span>
                <v-btn v-if="f.kind == 'done' && f.logIds?.length && !f.undone" size="x-small" variant="text" :loading="f.undoing" @click="undo(f)">Undo</v-btn>
            </li>
        </ul>
        <p v-if="error" class="sv-error">{{ error }}</p>
    </div>
</template>

<script setup lang="ts">
import {computed, onUnmounted, ref, watch} from 'vue'
import {homeApi} from '@/utils/homeApi'
import {voiceUi} from '@/composables/useScan'

type Feed = { id: number, kind: 'heard' | 'done' | 'error' | 'undo', text: string, logIds?: number[], undone?: boolean, undoing?: boolean }

const props = defineProps<{ foodId?: number | null, foodName?: string }>()
const emit = defineEmits<{ changed: [entryId: number | null], state: [s: string] }>()

const state = ref<'off' | 'connecting' | 'live' | 'listening' | 'working'>('off')
const feed = ref<Feed[]>([])
const error = ref('')
let pc: RTCPeerConnection | null = null
let dc: RTCDataChannel | null = null
let mic: MediaStream | null = null
let audioEl: HTMLAudioElement | null = null
let focusEntry: number | null = null
let seq = 0
let idleTimer: any = null

const statusText = computed(() => ({
    connecting: 'Connecting…', live: 'Listening — just talk', listening: 'Hearing you…', working: 'Updating…', off: '',
} as Record<string, string>)[state.value])

watch(state, s => { emit('state', s); voiceUi.state = s; if (s == 'off') { voiceUi.last = error.value; voiceUi.lastKind = error.value ? 'error' : '' } })
voiceUi.toggle = () => state.value == 'off' ? start() : stop()

function push(kind: Feed['kind'], text: string, extra: Partial<Feed> = {}) {
    feed.value.push({id: ++seq, kind, text, ...extra})
    voiceUi.last = text
    voiceUi.lastKind = kind
}

function send(ev: any) {
    if (dc?.readyState == 'open') dc.send(JSON.stringify(ev))
}

// stop on its own after a while of silence so the mic isn't left open
function bump() {
    clearTimeout(idleTimer)
    idleTimer = setTimeout(() => { if (state.value != 'off') { push('error', 'Stopped listening after 3 quiet minutes.'); stop() } }, 180000)
}

async function start() {
    if (state.value != 'off') return
    error.value = ''
    state.value = 'connecting'
    try {
        mic = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}})
        const secret = await homeApi('voice/session/', {})
        pc = new RTCPeerConnection()
        audioEl = new Audio()
        audioEl.autoplay = true
        pc.ontrack = e => { audioEl!.srcObject = e.streams[0] }
        mic.getTracks().forEach(t => pc!.addTrack(t, mic!))
        dc = pc.createDataChannel('oai-events')
        dc.onopen = () => { state.value = 'live'; sendContext(); bump() }
        dc.onmessage = e => onEvent(JSON.parse(e.data))
        pc.onconnectionstatechange = () => { if (pc && ['failed', 'closed'].includes(pc.connectionState)) { error.value = 'The voice connection dropped.'; stop() } }
        const offer = await pc.createOffer()
        await pc.setLocalDescription(offer)
        const r = await fetch('https://api.openai.com/v1/realtime/calls', {
            method: 'POST', body: offer.sdp, headers: {Authorization: `Bearer ${secret.value}`, 'Content-Type': 'application/sdp'},
        })
        if (!r.ok) throw new Error(`OpenAI wouldn’t connect (${r.status}).`)
        await pc.setRemoteDescription({type: 'answer', sdp: await r.text()})
    } catch (e: any) {
        error.value = e?.name == 'NotAllowedError' ? 'Kitchen needs microphone access for voice.' : (e?.message || 'Voice didn’t start.')
        stop(true)
    }
}

function stop(keepError = false) {
    clearTimeout(idleTimer)
    try { dc?.close() } catch (e) { /* closed */ }
    try { pc?.close() } catch (e) { /* closed */ }
    mic?.getTracks().forEach(t => t.stop())
    if (audioEl) audioEl.srcObject = null
    pc = null; dc = null; mic = null; audioEl = null
    state.value = 'off'
    if (!keepError) error.value = ''
}

async function sendContext() {
    if (!props.foodId) return
    try {
        const item = await homeApi('voice/tool/', {name: 'context', food_id: props.foodId})
        send({type: 'conversation.item.create', item: {type: 'message', role: 'system',
            content: [{type: 'input_text', text: `The item on screen is now: ${JSON.stringify(item)}`}]}})
    } catch (e) { /* the model will ask */ }
}

watch(() => props.foodId, (id, old) => { if (id != old) { focusEntry = null; if (state.value != 'off') sendContext() } })

async function onEvent(ev: any) {
    switch (ev.type) {
        case 'input_audio_buffer.speech_started':
            state.value = 'listening'; bump(); break
        case 'input_audio_buffer.speech_stopped':
            state.value = 'live'; break
        case 'conversation.item.input_audio_transcription.completed':
            if (ev.transcript?.trim()) push('heard', ev.transcript.trim())
            break
        case 'response.done': {
            const calls = (ev.response?.output ?? []).filter((o: any) => o.type == 'function_call')
            if (!calls.length) break
            state.value = 'working'
            for (const c of calls) await runCall(c)
            send({type: 'response.create'})
            state.value = 'live'
            break
        }
        case 'error':
            error.value = ev.error?.message || 'Voice error.'
            break
    }
}

async function runCall(c: any) {
    let out: any
    try {
        const last = [...feed.value].reverse().find(f => f.kind == 'done' && f.logIds?.length && !f.undone)
        out = await homeApi('voice/tool/', {name: c.name, arguments: c.arguments, food_id: props.foodId, entry_id: focusEntry,
            log_ids: c.name == 'undo_last' ? last?.logIds : undefined})
        if (out.ok) {
            if (c.name == 'undo_last') {
                if (last) last.undone = true
                push('undo', out.message)
            } else {
                push('done', out.message, {logIds: out.log_ids})
                if (out.entry_id) focusEntry = out.entry_id
            }
            emit('changed', focusEntry)
        } else {
            push('error', out.error)
        }
    } catch (e: any) {
        out = {ok: false, error: e.message}
        push('error', e.message)
    }
    send({type: 'conversation.item.create', item: {type: 'function_call_output', call_id: c.call_id, output: JSON.stringify(out)}})
}

async function undo(f: Feed) {
    f.undoing = true
    try {
        const r = await homeApi('voice/tool/', {name: 'undo_last', log_ids: f.logIds})
        if (r.ok) {
            f.undone = true
            emit('changed', null)
            send({type: 'conversation.item.create', item: {type: 'message', role: 'system', content: [{type: 'input_text', text: `The person tapped Undo on: ${f.text}`}]}})
        } else push('error', r.error)
    } catch (e: any) {
        push('error', e.message)
    } finally {
        f.undoing = false
    }
}

onUnmounted(() => { stop(); voiceUi.toggle = null })
defineExpose({start, stop, state})
</script>

<style scoped>
.sv { margin-top: 10px; padding: 10px 12px; border-radius: 12px; border: 1px solid rgba(var(--v-theme-primary), .35); background: rgba(var(--v-theme-primary), .05); }
.sv-head { display: flex; align-items: center; gap: 8px; }
.sv-dot { width: 10px; height: 10px; border-radius: 50%; background: rgb(var(--v-theme-primary)); }
.sv-connecting .sv-dot { opacity: .4; }
.sv-listening .sv-dot { animation: sv-pulse 1s ease-in-out infinite; }
.sv-working .sv-dot { background: rgb(var(--v-theme-warning)); }
@keyframes sv-pulse { 50% { transform: scale(1.5); opacity: .6; } }
@media (prefers-reduced-motion: reduce) { .sv-listening .sv-dot { animation: none; } }
.sv-status { font-size: .875rem; font-weight: 500; }
.sv-hint { font-size: .8125rem; color: rgba(var(--v-theme-on-surface), .64); margin: 6px 0 0; }
.sv-feed { list-style: none; padding: 0; margin: 4px 0 0; }
.sv-feed li { display: flex; align-items: center; gap: 8px; font-size: .875rem; padding: 3px 0; }
.sv-heard { color: rgba(var(--v-theme-on-surface), .64); font-style: italic; }
.sv-done .v-icon { color: rgb(var(--v-theme-success)); }
.sv-error { color: rgb(var(--v-theme-error)); }
.sv-feed .sv-error .v-icon { color: rgb(var(--v-theme-error)); }
.sv-undone { text-decoration: line-through; opacity: .6; }
.sv-error:is(p) { font-size: .8125rem; margin: 6px 0 0; }
</style>
