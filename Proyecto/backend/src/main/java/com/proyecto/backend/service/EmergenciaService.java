package com.proyecto.backend.service;

import com.proyecto.backend.client.BonitaClient;
import com.proyecto.backend.client.BonitaSession;
import com.proyecto.backend.dto.AporteOngResponse;
import com.proyecto.backend.dto.auth.LoginResponse;
import com.proyecto.backend.dto.EmergenciaParaLoteResponse;
import com.proyecto.backend.dto.EmergenciaRequest;
import com.proyecto.backend.dto.EmergenciaResponse;
import com.proyecto.backend.dto.OngResponse;
import com.proyecto.backend.dto.OfertasConsolidadasResponse;
import com.proyecto.backend.exception.AccesoDenegadoException;
import com.proyecto.backend.exception.RecursoNoEncontradoException;
import com.proyecto.backend.exception.ReglaNegocioException;
import com.proyecto.backend.mapper.EmergenciaMapper;
import com.proyecto.backend.model.Actividad;
import com.proyecto.backend.model.DetalleOferta;
import com.proyecto.backend.model.Emergencia;
import com.proyecto.backend.model.EstadoLote;
import com.proyecto.backend.model.ItemLote;
import com.proyecto.backend.model.Lote;
import com.proyecto.backend.model.Municipio;
import com.proyecto.backend.model.Oferta;
import com.proyecto.backend.repository.EmergenciaRepository;
import com.proyecto.backend.repository.LoteRepository;
import com.proyecto.backend.repository.MunicipioRepository;
import com.proyecto.backend.repository.OfertaRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
@RequiredArgsConstructor
@Slf4j
public class EmergenciaService {

    static final String TAREA_REGISTRAR_EMERGENCIA = "Registrar emergencia";

    private final EmergenciaRepository emergenciaRepository;
    private final MunicipioRepository municipioRepository;
    private final BonitaClient bonitaClient;
    private final EmergenciaMapper emergenciaMapper;
    private final LoteRepository loteRepository;
    private final ApplicationEventPublisher eventPublisher;
    private final OfertaRepository ofertaRepository;

    /**
     * Registra una emergencia: primero la guarda en la base (dentro de la transacción) y después, como
     * último paso, inicia el caso en Bonita y completa la tarea. Si Bonita falla se revierte todo: la
     * transacción hace rollback y se elimina el caso de Bonita si llegó a crearse. La notificación a
     * los coordinadores se publica como evento y se crea recién después del commit.
     */
    @Transactional
    public EmergenciaResponse registrarEmergencia(
            EmergenciaRequest request,
            Long municipioId,
            LoginResponse remitente,
            BonitaSession session) {

        log.info("Registrando emergencia. municipioId={}, usuario={}",
                municipioId, remitente.getUsername());

        Municipio municipio = municipioRepository.findById(municipioId)
                .orElseThrow(() -> new RecursoNoEncontradoException(
                        "Municipio no encontrado con ID: " + municipioId));

        Emergencia emergencia = emergenciaMapper.toEntity(request, municipio);
        emergencia.setFechaRegistro(LocalDateTime.now());

        if (request.actividades() != null && !request.actividades().isEmpty()) {
            List<Actividad> nuevasActividades = request.actividades().stream()
                    .map(actDto -> {
                        Actividad actividad = new Actividad();
                        actividad.setNombre(actDto.nombre());
                        actividad.setDescripcion(actDto.descripcion());
                        actividad.setEmergencia(emergencia); // Seteamos el dueño de la relación para la FK
                        return actividad;
                    })
                    .toList();
            
            emergencia.setActividades(nuevasActividades);
        } 

        Emergencia guardada = emergenciaRepository.save(emergencia);
        log.info("Emergencia guardada. emergenciaId={}", guardada.getId());

        String caseId = null;
        try {
            String processId = bonitaClient.buscarProcesoId(session);
            caseId = bonitaClient.iniciarCaso(session, processId);

            if (emergenciaRepository.existsByBonitaCaseId(caseId)) {
                throw new ReglaNegocioException("Bonita generó el caso " + caseId
                        + ", pero ya está vinculado a otra emergencia local. "
                        + "Revisá la sincronización de las bases antes de continuar; "
                        + "el motor puede haberse reiniciado conservando los datos locales.");
            }

            // Comprobar las restricciones antes de avanzar el caso. Un fallo debe quedar
            // dentro del catch para compensar el caso nuevo, no recién al hacer commit.
            guardada.setBonitaCaseId(caseId);
            guardada = emergenciaRepository.saveAndFlush(guardada);

            Map<String, Object> contrato = new LinkedHashMap<>();
            contrato.put("emergenciaId", guardada.getId());
            contrato.put("municipioId", municipio.getId());
            contrato.put("nivelGravedad", guardada.getNivelGravedad().name());
            contrato.put("zonaAfectada", guardada.getZonaAfectada());
            contrato.put("descripcion", guardada.getDescripcion());
            contrato.put("regionGroupPath", municipio.getRegion().getBonitaGroupPath());

            String tareaId = bonitaClient.buscarTareaPendiente(
                    session, caseId, TAREA_REGISTRAR_EMERGENCIA);
            bonitaClient.ejecutarTarea(session, tareaId, contrato);

        } catch (RuntimeException e) {
            log.error("Falló el registro en Bonita; se revierte la emergencia. emergenciaId={}, caseId={}",
                    guardada.getId(), caseId, e);
            compensarCaso(session, caseId);
            throw e;
        }

        log.info("Emergencia registrada. emergenciaId={}, municipioId={}, caseId={}",
                guardada.getId(), municipioId, caseId);

        eventPublisher.publishEvent(new EmergenciaRegistradaEvent(
                guardada.getId(),
                municipio.getNombre(),
                guardada.getNivelGravedad().name(),
                guardada.getZonaAfectada(),
                municipio.getRegion().getBonitaGroupPath(),
                remitente));

        return emergenciaMapper.toResponse(guardada);
    }

    /** Elimina el caso de Bonita si ya se creó; si no se puede, queda el aviso para limpieza manual. */
    private void compensarCaso(BonitaSession session, String caseId) {
        if (caseId == null) {
            return;
        }
        try {
            bonitaClient.cancelarCaso(session, caseId);
        } catch (RuntimeException e) {
            log.error("No se pudo eliminar el caso huérfano en Bonita; requiere limpieza manual. caseId={}",
                    caseId, e);
        }
    }

    @Transactional(readOnly = true)
    public Page<EmergenciaParaLoteResponse> obtenerEmergenciasParaLotes(Long regionId, int page, int size) {
        Pageable pageable = PageRequest.of(page, size);

        return emergenciaRepository
                .findEmergenciasParaLotes(regionId, pageable)
                .map(this::conUltimoLote);
    }

    /** Emergencias registradas por un municipio, de la más reciente a la más antigua. */
    @Transactional(readOnly = true)
    public List<EmergenciaParaLoteResponse> listarDeMunicipio(Long municipioId) {
        return emergenciaRepository.findByMunicipioIdOrderByFechaRegistroDesc(municipioId).stream()
                .map(this::conUltimoLote)
                .toList();
    }

    /**
     * Detalle de una emergencia. El operador municipal solo ve las de su municipio y el coordinador
     * las de su región; el auditor ve todas.
     */
    @Transactional(readOnly = true)
    public EmergenciaParaLoteResponse obtenerDetalle(Long id, LoginResponse usuario) {
        Emergencia emergencia = emergenciaRepository.findById(id)
                .orElseThrow(() -> new RecursoNoEncontradoException("No existe la emergencia " + id));

        Municipio municipio = emergencia.getMunicipio();
        boolean permitido = switch (usuario.getRole()) {
            case "MUNICIPAL" -> municipio.getId().equals(usuario.getMunicipioId());
            case "COORDINADOR" -> municipio.getRegion().getId().equals(usuario.getRegionId());
            case "AUDITOR" -> true;
            default -> false;
        };
        if (!permitido) {
            throw new AccesoDenegadoException("No tenés permiso para ver esta emergencia");
        }
        return conUltimoLote(emergencia);
    }

    private EmergenciaParaLoteResponse conUltimoLote(Emergencia emergencia) {
        var ultimoLote = loteRepository.findFirstByEmergenciaIdOrderByIdDesc(emergencia.getId());
        boolean vencidoSinOfertas = ultimoLote
                .map(lote -> LoteService.vencioSinOfertas(lote, ofertaRepository, LocalDateTime.now()))
                .orElse(false);
        return emergenciaMapper.toParaLoteResponse(emergencia, ultimoLote, vencidoSinOfertas);
    }

    /**
     * Ofertas que Bonita pide al vencer la ventana ("Obtener ofertas"). Si no hay ninguna, Bonita toma la rama
     * "No" de "¿Tiene 1 o más ofertas?" y devuelve el caso a "Desglosar": el lote se cancela acá mismo para que el
     * coordinador lo vea cancelado por falta de ofertas. Un reintento de Bonita sobre ese lote devuelve la lista vacía.
     */
    @Transactional
    public OfertasConsolidadasResponse obtenerOfertasConsolidadas(Long emergenciaId) {
        emergenciaRepository.findById(emergenciaId)
            .orElseThrow(() -> new RecursoNoEncontradoException("No existe la emergencia " + emergenciaId));

        Lote lote = loteRepository.findFirstByEmergenciaIdOrderByIdDesc(emergenciaId)
                .filter(l -> l.getEstado() == EstadoLote.ACTIVO || l.canceladoSinOfertas())
                .orElseThrow(() -> new RecursoNoEncontradoException("No existe un lote activo para la emergencia " + emergenciaId));

        if (lote.canceladoSinOfertas()) {
            return new OfertasConsolidadasResponse(emergenciaId, lote.getId(), List.of());
        }

        List<Oferta> ofertas = ofertaRepository.findOfertasConsolidadas(emergenciaId);

        if (ofertas.isEmpty() && lote.getFechaCierreOfertas() != null
                && !lote.getFechaCierreOfertas().isAfter(LocalDateTime.now())) {
            lote.setEstado(EstadoLote.CANCELADO);
            loteRepository.save(lote);
            log.info("Lote cancelado: la ventana venció sin ofertas. emergenciaId={}, loteId={}",
                    emergenciaId, lote.getId());
        }

        List<OfertasConsolidadasResponse.OfertaConsolidadaResponse> ofertasConsolidadas =
                ofertas.stream()
                        .map(this::mapearOfertaConsolidada)
                        .toList();

        return new OfertasConsolidadasResponse(
                emergenciaId,
                lote.getId(),
                ofertasConsolidadas
        );
    }

    private OfertasConsolidadasResponse.OfertaConsolidadaResponse mapearOfertaConsolidada(
            Oferta oferta) {
        List<OngResponse> ongs = oferta.getOngs().stream()
                .sorted(Comparator.comparing(ong -> ong.getRazonSocial().toLowerCase()))
                .map(ong -> new OngResponse(ong.getId(), ong.getCodigo(), ong.getRazonSocial()))
                .toList();

        Map<Long, List<DetalleOferta>> detallesPorItem = new LinkedHashMap<>();
        for (DetalleOferta detalle : oferta.getDetalles()) {
            detallesPorItem
                    .computeIfAbsent(detalle.getItemLote().getId(), id -> new ArrayList<>())
                    .add(detalle);
        }

        List<OfertasConsolidadasResponse.AporteConsolidadoResponse> aportes =
                detallesPorItem.values().stream()
                        .map(this::mapearAporteConsolidado)
                        .toList();

        return new OfertasConsolidadasResponse.OfertaConsolidadaResponse(
                oferta.getId(),
                oferta.getEstado().name(),
                oferta.getFechaOferta(),
                oferta.getFechaModificacion(),
                oferta.getNumeroVersion(),
                ongs,
                aportes
        );
    }

    private OfertasConsolidadasResponse.AporteConsolidadoResponse mapearAporteConsolidado(
            List<DetalleOferta> detalles) {
        ItemLote itemLote = detalles.get(0).getItemLote();

        List<AporteOngResponse> porOng = detalles.stream()
                .map(detalle -> new AporteOngResponse(
                        detalle.getOng().getId(),
                        detalle.getOng().getCodigo(),
                        detalle.getOng().getRazonSocial(),
                        detalle.getCantidadOfrecida()
                ))
                .toList();

        int totalOfrecido = detalles.stream()
                .mapToInt(DetalleOferta::getCantidadOfrecida)
                .sum();

        return new OfertasConsolidadasResponse.AporteConsolidadoResponse(
                itemLote.getId(),
                itemLote.getRecurso().getNombre(),
                itemLote.getCantidadRequerida(),
                totalOfrecido,
                porOng
        );
    }

}
